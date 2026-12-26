"""Read-only, workload-scoped Prometheus data for the control room."""
from concurrent.futures import ThreadPoolExecutor
import json
import math
import os
import re
import time
from urllib.parse import urlencode
from urllib.request import urlopen


def overview():
    base = os.environ.get("FINOPS_PROMETHEUS_URL", "").rstrip("/")
    workload = os.environ.get("FINOPS_WORKLOAD", "witness-app")
    namespace = os.environ.get("FINOPS_NAMESPACE", "demo")
    result = {"available": False, "workload": workload, "namespace": namespace,
              "grafana_url": f"http://localhost:3000/d/{workload}-finops", "series": {}}
    if not base:
        return {**result, "reason": "Prometheus connection is not configured"}
    if not all(re.fullmatch(r"[a-z0-9-]+", item) for item in (workload, namespace)):
        return {**result, "reason": "Invalid telemetry workload configuration"}
    pod = f'namespace="{namespace}",pod=~"{workload}-.*",container="demo-api"'
    http = f'namespace="{namespace}",service="{workload}",route="/work"'
    queries = {
        "cpu": f'max(sum by (pod) (rate(container_cpu_usage_seconds_total{{{pod}}}[1m]))) * 1000',
        "cpu_request": f'sum(kube_pod_container_resource_requests{{{pod},resource="cpu"}}) * 1000',
        "memory": f'max(container_memory_working_set_bytes{{{pod}}}) / 1048576',
        "memory_request": f'sum(kube_pod_container_resource_requests{{{pod},resource="memory"}}) / 1048576',
        "latency": f'1000 * histogram_quantile(0.95, sum by (le) (rate(demo_http_request_duration_seconds_bucket{{{http}}}[2m])))',
        "requests": f'sum(rate(demo_http_requests_total{{{http}}}[1m]))',
    }
    end = time.time()

    def fetch(item):
        name, query = item
        params = urlencode({"query": query, "start": end - 1200, "end": end, "step": "15s"})
        with urlopen(base + "/api/v1/query_range?" + params, timeout=4) as response:
            payload = json.load(response)
        if payload.get("status") != "success":
            raise RuntimeError("Prometheus query failed")
        values = payload["data"]["result"]
        return name, [[stamp, float(value)] for stamp, value in (values[0]["values"] if values else []) if math.isfinite(float(value))]
    try:
        with ThreadPoolExecutor(max_workers=6) as executor:
            result["series"] = dict(executor.map(fetch, queries.items()))
        result["available"] = bool(result["series"].get("cpu"))
        result["observed_at"] = end
    except Exception:
        result["reason"] = "Prometheus is temporarily unavailable"
    return result
