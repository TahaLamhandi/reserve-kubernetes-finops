"""Read-only discovery and resource analysis for operator-selected Kubernetes workloads."""

import json
import math
import re
import subprocess
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import linear_regression, mean
from urllib.parse import urlencode
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
NAME = re.compile(r"[a-z0-9](?:[-.a-z0-9]*[a-z0-9])?")
PRICING = {"cpu_core_hour": .031611, "memory_gib_hour": .004237, "hours_per_month": 730}


def command(parts, timeout=20):
    result = subprocess.run(parts, capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=timeout)
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout).strip()[-700:])
    return result.stdout.strip()


def name(value):
    if len(value) > 253 or not NAME.fullmatch(value):
        raise ValueError("Enter a valid Kubernetes resource name.")
    return value


def profiles():
    for context in command(["kubectl", "config", "get-contexts", "-o", "name"]).splitlines():
        yield {"profile": "default", "context": context}
    witness = ROOT / ".local/witness.kubeconfig"
    if witness.exists():
        for context in command(["kubectl", "--kubeconfig", str(witness), "config", "get-contexts", "-o", "name"]).splitlines():
            yield {"profile": "witness", "context": context}


def client(context, namespace, profile="default"):
    if not any(row == {"profile": profile, "context": context} for row in profiles()):
        raise ValueError("Select a context listed by rex contexts.")
    name(namespace)
    args = ["kubectl", "--context=" + context, "--namespace=" + namespace, "--request-timeout=8s"]
    if profile == "witness":
        args.append("--kubeconfig=" + str(ROOT / ".local/witness.kubeconfig"))

    def query(*parts):
        return json.loads(command(args + list(parts) + ["-o", "json"]))

    return query


def inventory(context, namespace, profile):
    kube = client(context, namespace, profile)
    rows = kube("get", "deployments")["items"]
    return [deployment_details(row) for row in sorted(rows, key=lambda item: item["metadata"]["name"])]


def container_details(container):
    resources = container.get("resources", {})
    return {"name": container["name"], "image": container.get("image"),
            "requests": resources.get("requests", {}), "limits": resources.get("limits", {})}


def deployment_details(row):
    metadata, spec = row["metadata"], row["spec"]
    return {"id": metadata["uid"], "name": metadata["name"], "namespace": metadata.get("namespace"),
            "labels": metadata.get("labels", {}), "strategy": spec.get("strategy", {}).get("type"),
            "ready": row.get("status", {}).get("readyReplicas", 0), "replicas": spec.get("replicas", 1),
            "containers": [container_details(item) for item in spec["template"]["spec"]["containers"]]}


def deployment_pods(kube, deployment, running_only=False):
    owner = {deployment["metadata"]["uid"]}
    sets = {item["metadata"]["uid"] for item in kube("get", "replicasets")["items"] if owned(item, owner)}
    pods = [item for item in kube("get", "pods")["items"] if owned(item, sets)]
    if running_only:
        return [item for item in pods if item.get("status", {}).get("phase") == "Running"
                and not item["metadata"].get("deletionTimestamp")]
    return pods


def topology(context, namespace, profile, workload=None):
    """Return confirmed cluster membership, health and owner-derived pod relationships."""
    kube = client(context, namespace, profile)
    notes = []

    def optional(kind):
        try:
            return kube("get", kind)["items"]
        except RuntimeError:
            notes.append(f"Kubernetes did not return {kind} for this context.")
            return []

    nodes = []
    for item in optional("nodes"):
        metadata, status = item["metadata"], item.get("status", {})
        ready = next((c["status"] for c in status.get("conditions", []) if c["type"] == "Ready"), "Unknown")
        nodes.append({"id": metadata["uid"], "name": metadata["name"], "ready": ready,
                      "capacity": status.get("capacity", {}), "allocatable": status.get("allocatable", {})})
    namespaces = [{"id": item["metadata"]["uid"], "name": item["metadata"]["name"],
                   "phase": item.get("status", {}).get("phase")} for item in optional("namespaces")]
    deployment = None
    pods = []
    if workload:
        raw = kube("get", "deployment", name(workload))
        deployment = deployment_details(raw)
        try:
            for item in deployment_pods(kube, raw):
                metadata, spec, status = item["metadata"], item["spec"], item.get("status", {})
                health = {entry["name"]: entry for entry in status.get("containerStatuses", [])}
                pods.append({"id": metadata["uid"], "name": metadata["name"], "node": spec.get("nodeName"),
                             "phase": status.get("phase"), "terminating": bool(metadata.get("deletionTimestamp")),
                             "containers": [{**container_details(c), "ready": health.get(c["name"], {}).get("ready")}
                                            for c in spec.get("containers", [])]})
        except RuntimeError:
            notes.append("Pod ownership data requires access to ReplicaSets and Pods in this namespace.")
    return {"nodes": nodes, "namespaces": namespaces, "deployment": deployment, "pods": pods, "notes": notes}


def number(quantity, resource):
    match = re.fullmatch(r"(\d*\.?\d+(?:[eE][+-]?\d+)?)([a-zA-Z]*)", str(quantity))
    if not match:
        raise ValueError(f"Unsupported Kubernetes quantity {quantity}.")
    value, suffix = match.groups()
    units = {"": 1, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3, "K": 1e3, "M": 1e6,
             "G": 1e9, "T": 1e12, "P": 1e15, "E": 1e18, "Ki": 2**10, "Mi": 2**20,
             "Gi": 2**30, "Ti": 2**40, "Pi": 2**50, "Ei": 2**60}
    if suffix not in units:
        raise ValueError(f"Unsupported Kubernetes unit {suffix}.")
    return float(value) * units[suffix] * (1000 if resource == "cpu" else 1 / 2**20)


def series(port, query, start, end, step):
    if not 1 <= port <= 65535:
        raise ValueError("Enter a localhost Prometheus port between 1 and 65535.")
    url = f"http://127.0.0.1:{port}/api/v1/query_range?"
    params = urlencode(dict(query=query, start=start, end=end, step=step))
    try:
        with urlopen(url + params, timeout=10) as response:
            result = json.load(response)
    except OSError as error:
        raise RuntimeError("Prometheus is unreachable. Forward the selected cluster's Prometheus service to the configured localhost port.") from error
    if result.get("status") != "success":
        raise RuntimeError("Prometheus did not return usable series.")
    data = {}
    for row in result["data"]["result"]:
        samples = [(at, float(v)) for at, v in row["values"] if math.isfinite(float(v)) and float(v) >= 0]
        data[row["metric"]["pod"]] = samples
    return data


def demand_forecast(samples, end):
    """Predict the next hour from hourly p95 only when the trend beats persistence on held-out data."""
    hours = defaultdict(list)
    for at, value in samples:
        hours[math.floor((at - end - 1) / 3600)].append(value)
    buckets = sorted((hour, sorted(values)) for hour, values in hours.items()
                     if hour <= -1 and len(values) >= 6)
    if len(buckets) < 8 or [hour for hour, _ in buckets] != list(range(-len(buckets), 0)):
        return None
    x = [hour for hour, _ in buckets]
    y = [values[math.ceil(.95 * len(values)) - 1] for _, values in buckets]
    trend = linear_regression(x[:-2], y[:-2])
    trend_error = mean(abs(trend.slope * hour + trend.intercept - value) for hour, value in zip(x[-2:], y[-2:]))
    flat_error = mean(abs(value - y[-3]) for value in y[-2:])
    if trend.slope <= 0 or trend_error >= flat_error:
        return None
    return linear_regression(x, y).intercept


def sizing(data, pods, current, resource, step, start, end):
    sequences = [data.get(pod, []) for pod in pods]
    policy = (1.30, 1.05, 50) if resource == "cpu" else (1.25, 1.10, 64)
    count = min(map(len, sequences), default=0)
    span = min((row[-1][0] - row[0][0] for row in sequences if row), default=0)
    coverage = min(1, count / (1 + (end - start) // step))
    fresh = all(row and end - row[-1][0] <= max(2 * step, 120) for row in sequences)
    usable = count >= 20 and coverage >= .7 and span >= .7 * (end - start) and fresh
    quality = {"samples": count, "observed": usable, "coverage": round(100 * coverage), "fresh": fresh}
    if not usable:
        return {"current": current, "proposed": current, **quality}
    values = [sorted(value for _, value in row) for row in sequences]
    p95 = max(row[math.ceil(len(row) * .95) - 1] for row in values)
    peak = max(row[-1] for row in values)
    forecasts = [demand_forecast(row, end) for row in sequences]
    prediction = max((value for value in forecasts if value is not None), default=0)
    estimate = math.ceil(max(p95 * policy[0], peak * policy[1], policy[2], current * .5, prediction * policy[0]))
    result = {"current": current, "proposed": estimate, **quality,
              "p95": round(p95, 2), "peak": round(peak, 2)}
    if prediction:
        result["forecast"] = round(prediction, 2)
    return result


def owned(item, uids):
    return any(ref.get("controller") and ref.get("uid") in uids for ref in item["metadata"].get("ownerReferences", []))


def chart_samples(data, pods):
    readings = defaultdict(list)
    for pod in pods:
        for stamp, value in data.get(pod, []):
            readings[stamp].append(value)
    # Compare only timestamps at which all selected running replicas reported usage.
    return [[stamp, round(mean(values), 3)] for stamp, values in sorted(readings.items())
            if len(values) == len(pods)]


def matches_labels(selector, labels):
    if selector is None or any(labels.get(key) != value for key, value in selector.get("matchLabels", {}).items()):
        return False
    for expression in selector.get("matchExpressions", []):
        key, operator = expression["key"], expression["operator"]
        allowed = expression.get("values", [])
        value = labels.get(key)
        checks = {"In": value in allowed, "NotIn": value not in allowed,
                  "Exists": key in labels, "DoesNotExist": key not in labels}
        if not checks.get(operator, False):
            return False
    return True


def analyze(context, namespace, profile, workload, container, hours=24, port=9090):
    if not .1 <= hours <= 168:
        raise ValueError("Select an observation window between six minutes and seven days.")
    kube = client(context, namespace, profile)
    deployment = kube("get", "deployment", name(workload))
    configured = next((c for c in deployment["spec"]["template"]["spec"]["containers"]
                       if c["name"] == name(container)), None)
    if configured is None:
        raise ValueError("Select a container from the Deployment.")
    requests = configured.get("resources", {}).get("requests", {})
    if any(key not in requests or number(requests[key], key) <= 0 for key in ("cpu", "memory")):
        raise ValueError("Set positive CPU and memory requests before generating a rightsize proposal.")
    replicas = deployment["spec"].get("replicas", 1)
    pods = deployment_pods(kube, deployment, running_only=True)
    if not pods:
        raise ValueError("No running pods found for the selected Deployment.")

    pattern = "|".join(re.escape(name(item["metadata"]["name"])) for item in pods)
    labels = f'namespace="{namespace}",pod=~{json.dumps(pattern)},container="{container}"'
    queries = {
        "cpu": f"sum by (pod) (rate(container_cpu_usage_seconds_total{{{labels}}}[2m])) * 1000",
        "memory": f"sum by (pod) (container_memory_working_set_bytes{{{labels}}}) / 1048576",
    }
    end = int(time.time())
    start = end - int(hours * 3600)
    step = max(15, math.ceil((end - start) / 600))
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = {key: pool.submit(series, port, query, start, end, step) for key, query in queries.items()}
        metrics = {key: task.result() for key, task in futures.items()}
    pod_names = [p["metadata"]["name"] for p in pods]
    resources = {key: sizing(values, pod_names, number(requests[key], key), key, step, start, end)
                 for key, values in metrics.items()}
    history = {key: chart_samples(values, pod_names) for key, values in metrics.items()}
    for key, readings in history.items():
        if readings:
            resources[key]["average"] = round(mean(value for _, value in readings), 2)
    findings = []
    blocked = set()
    if len(pods) != replicas or deployment.get("status", {}).get("readyReplicas", 0) != replicas:
        findings.append("The Deployment is not fully ready. Review rollout health before resizing.")
        blocked.update(resources)
    try:
        hpas = kube("get", "horizontalpodautoscalers")["items"]
    except RuntimeError:
        hpas = []
        blocked.update(resources)
        findings.append("HPA visibility is unavailable. Grant read access before preparing a proposal.")
    for item in hpas:
        spec = item["spec"]
        target = spec["scaleTargetRef"]
        if target["kind"] != "Deployment" or target["name"] != workload:
            continue
        if "targetCPUUtilizationPercentage" in spec:
            blocked.add("cpu")
        for metric in spec.get("metrics", []):
            config = metric.get("resource") or metric.get("containerResource") or {}
            if config.get("target", {}).get("type") == "Utilization" and config.get("container", container) == container:
                blocked.add(config.get("name"))
        findings.append(f"HPA {item['metadata']['name']} manages this Deployment. Review utilization targets when requests change.")
    try:
        vpas = kube("get", "verticalpodautoscalers")["items"]
    except RuntimeError as error:
        vpas = []
        if "doesn't have a resource type" not in str(error):
            blocked.update(resources)
            findings.append("VPA visibility is unavailable. Check permissions before preparing a proposal.")
    for item in vpas:
        spec = item["spec"]
        if spec["targetRef"]["kind"] != "Deployment" or spec["targetRef"]["name"] != workload:
            continue
        if spec.get("updatePolicy", {}).get("updateMode", "Auto") != "Off":
            blocked.update(resources)
            findings.append("An active VPA controls this Deployment. Coordinate the change with VPA policy.")
        for advice in item.get("status", {}).get("recommendation", {}).get("containerRecommendations", []):
            if advice["containerName"] == container:
                for key, metrics in resources.items():
                    floor = advice.get("lowerBound", {}).get(key)
                    if floor:
                        metrics["proposed"] = max(metrics["proposed"], math.ceil(number(floor, key)))
    statuses = [status for pod in pods for status in pod.get("status", {}).get("containerStatuses", [])
                if status["name"] == container]
    restarts = sum(status.get("restartCount", 0) for status in statuses)
    oom = any(any(status.get(field, {}).get("terminated", {}).get("reason") == "OOMKilled"
                  for field in ("lastState", "state")) for status in statuses)
    if restarts:
        findings.append(f"{restarts} container restarts across the current replicas.")
    if oom:
        blocked.add("memory")
        findings.append("OOMKilled detected. Investigate memory pressure before reducing memory requests.")
    try:
        budgets = kube("get", "poddisruptionbudgets")["items"]
    except RuntimeError:
        budgets = []
    labels = deployment["spec"]["template"]["metadata"].get("labels", {})
    for budget in budgets:
        allowed = budget.get("status", {}).get("disruptionsAllowed")
        if matches_labels(budget["spec"].get("selector"), labels) and allowed == 0:
            findings.append(f"Pod disruption budget {budget['metadata']['name']} currently allows no voluntary disruptions.")
    for key, value in resources.items():
        value["blocked"] = key in blocked
        if value["blocked"] or not value["observed"]:
            value["proposed"] = value["current"]
    if not all(item["observed"] for item in resources.values()):
        findings.append("Incomplete history for the current pod set. Select a shorter representative window or collect more samples.")
    limits = configured.get("resources", {}).get("limits", {})
    for key in resources:
        if key in limits and resources[key]["proposed"] > number(limits[key], key):
            resources[key]["proposed"] = resources[key]["current"]
            findings.append(f"The measured {key} needs more headroom than the configured limit allows.")
    hourly_delta = replicas * ((resources["cpu"]["current"] - resources["cpu"]["proposed"]) * PRICING["cpu_core_hour"] / 1000 +
                               (resources["memory"]["current"] - resources["memory"]["proposed"]) * PRICING["memory_gib_hour"] / 1024)
    return dict(context=context, namespace=namespace, profile=profile, workload=workload, container=container,
                replicas=replicas, resources=resources, raw_requests=requests, limits=limits, findings=findings,
                monthly_estimate=round(hourly_delta * PRICING["hours_per_month"], 4), pricing=PRICING, history=history, step=step,
                hours=hours, start=start, end=end)


def argo_status(context, profile, namespace, application):
    kube = client(context, namespace, profile)
    app = kube("get", "application.argoproj.io", name(application))
    spec, status = app["spec"], app.get("status", {})
    automatic = spec.get("syncPolicy", {}).get("automated")
    operation = status.get("operationState", {})
    return {"name": application, "automated": automatic is not None and automatic.get("enabled") is not False,
            "sync": status.get("sync", {}).get("status"), "health": status.get("health", {}).get("status"),
            "revision": status.get("sync", {}).get("revision"),
            "last_sync": (status.get("history") or [{}])[-1].get("deployedAt"),
            "operation": operation.get("phase"), "target": spec.get("source", {}).get("targetRevision"),
            "destination": spec.get("destination", {}), "source": spec.get("source", {}),
            "managed": [{"kind": item.get("kind"), "name": item.get("name"), "namespace": item.get("namespace")}
                        for item in status.get("resources", [])],
            "multi_source": bool(spec.get("sources"))}
