"""Build a recommendation input from Prometheus and a VPA object.

Port-forward Prometheus to localhost:9090 before running this script.
"""
import argparse
import json
import math
import re
import subprocess
from decimal import Decimal, ROUND_CEILING
from pathlib import Path
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode
from urllib.request import urlopen


def query_range(base, query, start, end, step="15s"):
    params = urlencode({"query": query, "start": start, "end": end, "step": step})
    with urlopen(f"{base}/api/v1/query_range?{params}", timeout=20) as response:
        payload = json.load(response)
    if payload["status"] != "success":
        raise RuntimeError(payload)
    return payload["data"]["result"]


def max_series(series):
    """Requests apply per pod; size for the busiest observed replica."""
    totals = {}
    for item in series:
        for stamp, value in item["values"]:
            number = float(value)
            if not math.isfinite(number) or number < 0:
                raise RuntimeError("Invalid usage sample")
            totals[stamp] = max(totals.get(stamp, 0), number)
    return totals


def quantity(value, resource):
    """Convert Kubernetes quantities to rounded-up millicores or MiB."""
    match = re.fullmatch(r'([0-9]+(?:\.[0-9]+)?)([a-zA-Z]*)', value)
    if not match:
        raise ValueError(f"Unsupported {resource} quantity: {value}")
    number, suffix = match.groups()
    factors = ({"": 1000, "m": 1, "u": Decimal('0.001'), "n": Decimal('0.000001')}
               if resource == "cpu" else
               {"": 1, "Ki": 1024, "Mi": 1024**2, "Gi": 1024**3, "Ti": 1024**4,
                "k": 1000, "M": 1000**2, "G": 1000**3, "T": 1000**4})
    if suffix not in factors:
        raise ValueError(f"Unsupported {resource} quantity: {value}")
    result = Decimal(number) * factors[suffix]
    if resource != "cpu":
        result /= 1048576
    return int(result.to_integral_value(rounding=ROUND_CEILING))


def query_instant(base, query):
    with urlopen(f"{base}/api/v1/query?{urlencode({'query': query})}", timeout=20) as response:
        payload = json.load(response)
    if payload["status"] != "success":
        raise RuntimeError(f"Prometheus query failed: {payload}")
    result = payload["data"]["result"]
    if len(result) != 1:
        raise RuntimeError(f"Missing or ambiguous metric: {query}")
    value = float(result[0]["value"][1])
    if not math.isfinite(value):
        raise RuntimeError(f"Non-finite metric: {query}")
    return value


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--prometheus", default="http://localhost:9090")
    parser.add_argument("--kubeconfig", required=True)
    parser.add_argument("--context", required=True)
    parser.add_argument("--workload", default="demo-app")
    parser.add_argument("--hours", type=float, default=1)
    parser.add_argument("--namespace", default="demo")
    parser.add_argument("--store", action="store_true", help="Measure Fansy's catalogue, product and cart routes")
    parser.add_argument("--representative", action="store_true", help="Confirm the observed traffic represents the intended workload")
    parser.add_argument("--latency-slo-ms", type=float, default=500)
    parser.add_argument("--error-rate-slo", type=float, default=0.01)
    parser.add_argument("--cpu-price", type=float, default=0.031611)
    parser.add_argument("--memory-price", type=float, default=0.004237)
    parser.add_argument("--output", default=".local/observation.json")
    args = parser.parse_args()
    for value in (args.workload, args.namespace):
        if not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]*[a-z0-9])?', value):
            parser.error("workload and namespace must be Kubernetes names")
    if not 0 < args.hours <= 24:
        parser.error("hours must be positive and at most 24")
    end = datetime.now(timezone.utc).timestamp()
    start = end - timedelta(hours=args.hours).total_seconds()
    pod = f'{args.workload}-[a-z0-9]+-[a-z0-9]+'
    cpu_query = f'sum by (pod) (rate(container_cpu_usage_seconds_total{{namespace="{args.namespace}",pod=~"{pod}",container="demo-api"}}[1m]))'
    memory_query = f'sum by (pod) (container_memory_working_set_bytes{{namespace="{args.namespace}",pod=~"{pod}",container="demo-api"}})'
    cpu = max_series(query_range(args.prometheus, cpu_query, start, end))
    memory = max_series(query_range(args.prometheus, memory_query, start, end))
    stamps = sorted(cpu.keys() & memory.keys())
    samples = [{"observed_at": datetime.fromtimestamp(t, timezone.utc).isoformat(),
                "cpu_millicores": cpu[t] * 1000, "memory_mib": memory[t] / 1048576} for t in stamps]
    if len(samples) < 20:
        raise RuntimeError("Insufficient paired CPU and memory samples")
    kubectl = ["kubectl", "--kubeconfig", args.kubeconfig, "--context", args.context, "-n", args.namespace]
    deployment = json.loads(subprocess.check_output(kubectl + ["get", "deployment", args.workload, "-o", "json"]))
    requests = deployment["spec"]["template"]["spec"]["containers"][0]["resources"]["requests"]
    vpa = json.loads(subprocess.check_output(kubectl + ["get", "vpa", args.workload, "-o", "json"]))
    target = (vpa.get("status", {}).get("recommendation", {}).get("containerRecommendations") or [{}])[0].get("target", {})
    route = "/api/store/.*" if args.store else "/work"
    labels = f'namespace="{args.namespace}",service="{args.workload}",route=~"{route}"'
    window = f'{max(60, int(args.hours * 3600))}s'
    latency = query_instant(args.prometheus, f'histogram_quantile(0.95, sum by (le) (rate(demo_http_request_duration_seconds_bucket{{{labels}}}[{window}])))') * 1000
    errors = query_instant(args.prometheus, f'sum(rate(demo_http_requests_total{{{labels},status!~"2..|3.."}}[{window}])) or vector(0)')
    traffic = query_instant(args.prometheus, f'sum(rate(demo_http_requests_total{{{labels}}}[{window}]))')
    observed_requests = query_instant(args.prometheus, f'sum(increase(demo_http_requests_total{{{labels}}}[{window}]))')
    payload = {
        "workload": args.workload,
        "schema_version": 1,
        "namespace": args.namespace,
        "observed_requests": int(observed_requests),
        "representative": args.representative,
        "samples": samples,
        "current_cpu_millicores": quantity(requests["cpu"], "cpu"),
        "current_memory_mib": quantity(requests["memory"], "memory"),
        "p95_latency_ms": latency,
        "latency_slo_ms": args.latency_slo_ms,
        "error_rate": errors / traffic if traffic > 0 else 1,
        "error_rate_slo": args.error_rate_slo,
        "cpu_price_per_core_hour": args.cpu_price,
        "memory_price_per_gib_hour": args.memory_price,
        "vpa_cpu_millicores": quantity(target["cpu"], "cpu") if target.get("cpu") else None,
        "vpa_memory_mib": quantity(target["memory"], "memory") if target.get("memory") else None,
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({"collected_at": datetime.now(timezone.utc).isoformat(), "recommendation_input": payload}, indent=2))
    print(f"Saved {len(samples)} paired samples to {output}")


if __name__ == "__main__":
    main()
