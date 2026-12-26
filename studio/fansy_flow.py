"""Measure the Fansy store and test a candidate without resizing the live store."""
import json
import sys
from datetime import datetime, timezone

import yaml

from app.decision import RecommendationInput, recommend
from app.validation import validate
from studio.rex import number

STORE = "fansy"
PREVIEW = "fansy-preview"
BENCHMARK = "2m"
RATE = 10


def snapshot(kube, execute, release=STORE):
    deployment = json.loads(execute(kube + ["get", "deployment", release, "-o", "json"]))
    container = deployment["spec"]["template"]["spec"]["containers"][0]
    selectors = ",".join(f"{key}={value}" for key, value in deployment["spec"]["selector"]["matchLabels"].items())
    pods = json.loads(execute(kube + ["get", "pods", "-l", selectors, "-o", "json"]))["items"]
    return {
        "deployment": release, "namespace": deployment["metadata"]["namespace"], "uid": deployment["metadata"]["uid"],
        "image": container["image"], "requests": container["resources"]["requests"],
        "limits": container["resources"].get("limits", {}), "replicas": deployment["spec"].get("replicas", 1),
        "ready": deployment["status"].get("readyReplicas", 0),
        "pods": [{"name": pod["metadata"]["name"], "phase": pod["status"]["phase"],
                  "ready": next((item["ready"] for item in pod["status"].get("containerStatuses", [])
                                 if item["name"] == container["name"]), False)}
                 for pod in pods if not pod["metadata"].get("deletionTimestamp")],
    }


def check_snapshot(before, live):
    if (any(before[key] != live[key] for key in ("uid", "image", "requests", "limits", "replicas"))
            or not live["replicas"] or live["ready"] != live["replicas"]):
        raise RuntimeError("The live Fansy deployment changed or is still rolling out. Run a fresh experiment.")


def check_cadence(baseline, candidate):
    rates = [result.get("throughput", 0) for result in (baseline, candidate)]
    if any(not .9 * RATE <= rate <= 1.1 * RATE for rate in rates) or abs(rates[0] - rates[1]) > .05 * RATE:
        raise ValueError("The load generator did not sustain comparable traffic rates.")


def measure(root, folder, kube, helm, execute, traffic, update):
    folder.mkdir()
    before = snapshot(kube, execute)
    check_snapshot(before, before)
    settings = json.loads(execute(helm + ["get", "values", STORE, "-o", "json"]))
    image_ref = "{repository}:{tag}".format(**settings["image"])
    if image_ref != before["image"]:
        raise RuntimeError("Fansy's Helm image differs from the running store.")
    settings["replicaCount"] = before["replicas"]
    settings["resources"] = {key: before[key].copy() for key in ("requests", "limits")}
    (folder / "baseline.yaml").write_text(yaml.safe_dump(settings), encoding="utf-8")
    for source, target in (("values.yaml", "chart-defaults.yaml"), ("templates/dashboard.yaml", "dashboard.yaml")):
        (folder / target).write_bytes((root / "charts/demo-app" / source).read_bytes())
    update("observing", cluster_before=before, note="k6 is sending catalogue, product and cart traffic to the live Fansy store.")
    observation_result, _ = traffic(folder, "observation-load", "7m", STORE, "fansy.js")
    observation = folder / "observation.json"
    execute([sys.executable, "scripts/collect-observations.py", "--kubeconfig", kube[2], "--context", "kind-witness",
             "--workload", STORE, "--hours", "0.1", "--representative", "--store", "--output", observation])
    decision = recommend(RecommendationInput(**json.loads(observation.read_text())["recommendation_input"]))
    if not decision["approved_for_test"]:
        update("blocked", decision=decision, note=decision["reason"])
        return
    candidate = decision["candidate"]
    settings["resources"]["requests"] = {"cpu": f"{candidate['cpu_millicores']}m", "memory": f"{candidate['memory_mib']}Mi"}
    candidate_file = folder / "candidate.yaml"
    candidate_file.write_text(yaml.safe_dump(settings), encoding="utf-8")
    compare_candidate(folder, kube, helm, execute, traffic, update, before, decision, observation_result)


def compare_candidate(folder, kube, helm, execute, traffic, update, before, decision, observation_result, prefix=""):
    candidate_file = folder / "candidate.yaml"
    settings = yaml.safe_load(candidate_file.read_text(encoding="utf-8"))
    check_snapshot(before, snapshot(kube, execute))
    update("testing", decision=decision, note="Recording a matched baseline run on the live store.")
    baseline, baseline_window = traffic(folder, prefix+"baseline", BENCHMARK, STORE, "fansy.js")
    update("testing", note="Launching the isolated candidate and replaying the same shopping traffic.")
    execute(helm + ["upgrade", "--install", PREVIEW, "charts/demo-app", "-f", candidate_file, "--atomic", "--timeout", "120s"])
    tested = snapshot(kube, execute, PREVIEW)
    if tested["requests"] != settings["resources"]["requests"] or tested["image"] != before["image"]:
        raise RuntimeError("The preview does not match the proposed requests and tested store image.")
    after, after_window = traffic(folder, prefix+"candidate", BENCHMARK, PREVIEW, "fansy.js")
    check_snapshot(before, snapshot(kube, execute))
    resources = [round(number(record["requests"][key], key),6) for record in (before, tested) for key in ("cpu", "memory")]
    cost = decision["cost"]
    report = {"workload": "demo/fansy", "resources": resources, "baseline": baseline, "candidate": after,
              "windows": {"baseline": baseline_window, "candidate": after_window},
              "duration": BENCHMARK, "rate": RATE, "observation": observation_result,
              "estimated_cost": {"before_hourly": cost["before_hourly"], "after_hourly": cost["after_hourly"],
                                 "savings_percent": cost["savings_percent"]},
              "created_at": datetime.now(timezone.utc).isoformat(), "passed": False}
    try:
        validate(baseline, after, resources)
    except ValueError as error:
        report["error"] = str(error)
    else:
        try:
            check_cadence(baseline, after)
        except ValueError as error:
            report["error"] = str(error)
            (folder / (prefix+"validation.json")).write_text(json.dumps(report, indent=2), encoding="utf-8")
            if not prefix:
                update("testing", note="The measured traffic rate was uneven. Repeating the pair once.")
                compare_candidate(folder, kube, helm, execute, traffic, update, before, decision, observation_result, "retry-")
                return
        else:
            report["passed"] = True
    (folder / (prefix+"validation.json")).write_text(json.dumps(report, indent=2), encoding="utf-8")
    if report["passed"]:
        update("review", report=report, cluster_candidate=tested,
               note="The candidate passed. The live Fansy store still has its baseline requests.")
    else:
        update("blocked", report=report, cluster_candidate=tested, note=report["error"])
