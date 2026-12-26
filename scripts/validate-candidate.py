"""Repeatable kind baseline/candidate comparison with evidence and recovery.

Uses the currently deployed application as baseline and restores its Helm
revision on completion or failure. Never changes the approved Git values.
"""
import argparse
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/demo-api"))
from app.validation import summary, validate
from app.decision import RecommendationInput, recommend

spec = importlib.util.spec_from_file_location("collector", ROOT / "scripts/collect-observations.py")
collector = importlib.util.module_from_spec(spec)
spec.loader.exec_module(collector)


def execute(command, check=True):
    result = subprocess.run(list(map(str, command)), text=True, capture_output=True)
    if check and result.returncode:
        raise RuntimeError(f"Command failed ({result.returncode}): {command[0]}\n{result.stderr[-3000:]}\n{result.stdout[-1000:]}")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kubeconfig", required=True)
    parser.add_argument("--context", required=True)
    parser.add_argument("--cluster", required=True)
    parser.add_argument("--release", default="demo-app")
    parser.add_argument("--namespace", default="demo")
    parser.add_argument("--candidate-values", default="charts/demo-app/values-candidate.yaml")
    parser.add_argument("--observation")
    parser.add_argument("--output", default=".local/validation")
    parser.add_argument("--duration", default="2m")
    parser.add_argument("--rollback-drill", action="store_true")
    parser.add_argument("--cpu-price", type=float, default=0.031611)
    parser.add_argument("--memory-price", type=float, default=0.004237)
    args = parser.parse_args()
    output = (ROOT / args.output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    helm = str(ROOT / ".tools/helm.exe") if os.name == "nt" else shutil.which("helm")
    kubectl = ["kubectl", "--kubeconfig", args.kubeconfig, "--context", args.context, "-n", args.namespace]
    helm_base = [helm, "--kubeconfig", args.kubeconfig, "--kube-context", args.context, "-n", args.namespace]
    report = {"created_at": datetime.now(timezone.utc).isoformat(), "passed": False,
              "workload": f"{args.namespace}/{args.release}", "duration": args.duration,
              "price_basis": "Illustrative resource reservation cost, not a cloud bill"}
    history = json.loads(execute(helm_base + ["history", args.release, "-o", "json"]).stdout)
    revision = next(item["revision"] for item in reversed(history) if item["status"] == "deployed")
    changed = False
    data = None
    decision = None
    if args.observation:
        snapshot = json.loads(Path(args.observation).read_text(encoding="utf-8"))
        data = RecommendationInput(**snapshot["recommendation_input"])
        decision = recommend(data)
        if not decision["approved_for_test"]:
            raise SystemExit(decision["reason"])

    def deployment():
        return json.loads(execute(kubectl + ["get", "deployment", args.release, "-o", "json"]).stdout)

    def requests():
        values = deployment()["spec"]["template"]["spec"]["containers"][0]["resources"]["requests"]
        return [collector.quantity(values["cpu"], "cpu"), collector.quantity(values["memory"], "memory")]

    def load(name, duration):
        started_at = datetime.now(timezone.utc).isoformat()
        service = execute(kubectl + ["get", "service", args.release, "-o", "jsonpath={.spec.clusterIP}"]).stdout
        # Share the kind node's network so ClusterIP routing works on Windows and Linux.
        docker = ["docker", "run", "--rm", "--network", f"container:{args.cluster}-control-plane"]
        if os.name != "nt":
            docker += ["--user", f"{os.getuid()}:{os.getgid()}"]
        docker += ["-e", f"BASE_URL=http://{service}", "-e", f"DURATION={duration}",
                   "-v", f"{ROOT / 'load'}:/scripts:ro", "-v", f"{output}:/results",
                   "grafana/k6:0.56.0", "run", "--quiet", "--summary-export", f"/results/{name}.json", "/scripts/work.js"]
        stop = threading.Event()
        usage = []

        def sample_usage():
            while not stop.is_set():
                result = execute(kubectl + ["top", "pod", "-l", f"app.kubernetes.io/instance={args.release}", "--no-headers"], check=False)
                if result.returncode == 0:
                    usage.append({"at": datetime.now(timezone.utc).isoformat(), "pod_usage": result.stdout.strip()})
                stop.wait(5)
        thread = threading.Thread(target=sample_usage, daemon=True)
        thread.start()
        print(f"Measuring {name} for {duration}", flush=True)
        try:
            result = execute(docker, check=False)
        finally:
            stop.set()
            thread.join(timeout=20)
        (output / f"{name}-usage.json").write_text(json.dumps(usage, indent=2), encoding="utf-8")
        (output / f"{name}.log").write_text(result.stdout + result.stderr, encoding="utf-8")
        if result.returncode:
            raise RuntimeError(f"{name} load thresholds failed; see {output / (name + '.log')}")
        if not usage or not any(item["pod_usage"] for item in usage):
            raise RuntimeError("Metrics Server did not provide CPU/memory evidence")
        report.setdefault("windows", {})[name] = {"start": started_at, "end": datetime.now(timezone.utc).isoformat()}
        return summary(json.loads((output / f"{name}.json").read_text(encoding="utf-8")))

    try:
        baseline_requests = requests()
        report["baseline"] = load("baseline", args.duration)
        changed = True
        execute(helm_base + ["upgrade", args.release, ROOT / "charts/demo-app", "--reset-then-reuse-values", "-f", ROOT / args.candidate_values, "--wait", "--timeout", "120s"])
        candidate_requests = requests()
        report["resources"] = baseline_requests + candidate_requests
        report["candidate"] = load("candidate", args.duration)
        cpu_price = data.cpu_price_per_core_hour if data else args.cpu_price
        memory_price = data.memory_price_per_gib_hour if data else args.memory_price
        validate(report["baseline"], report["candidate"], report["resources"], cpu_price, memory_price)
        before = baseline_requests[0] / 1000 * cpu_price + baseline_requests[1] / 1024 * memory_price
        after = candidate_requests[0] / 1000 * cpu_price + candidate_requests[1] / 1024 * memory_price
        report["estimated_cost"] = {"before_hourly": before, "after_hourly": after,
                                    "savings_percent": (before - after) / before * 100,
                                    "cpu_price_per_core_hour": cpu_price, "memory_price_per_gib_hour": memory_price}
        if args.observation:
            if [data.current_cpu_millicores, data.current_memory_mib] != baseline_requests:
                raise ValueError("Observation baseline differs from deployment")
            if list(decision["candidate"].values()) != candidate_requests:
                raise ValueError("Deployed candidate differs from recommendation")
            report["recommendation"] = decision
        if args.rollback_drill:
            # Deliberately fail only this local demo release, then restore baseline.
            failed = execute(helm_base + ["upgrade", args.release, ROOT / "charts/demo-app", "--reset-then-reuse-values",
                                         "--set-string", "image.tag=rollback-drill-missing-image", "--wait", "--timeout", "25s"], check=False)
            if failed.returncode == 0:
                raise RuntimeError("Rollback drill did not produce the expected failed rollout")
            report["rollback_drill"] = {"failed_rollout_detected": True}
        report["passed"] = True
    except Exception as error:
        report["error"] = str(error)
    finally:
        if changed:
            try:
                execute(helm_base + ["rollback", args.release, revision, "--wait", "--timeout", "120s"])
                report["baseline_restored"] = True
                if args.rollback_drill and report["passed"]:
                    report["recovery"] = load("recovery", "30s")
                    report["rollback_drill"]["recovery_verified"] = True
            except Exception as error:
                report["passed"] = False
                report["recovery_error"] = str(error)
        report["created_at"] = datetime.now(timezone.utc).isoformat()
        (output / "validation.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2), flush=True)
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
