"""Loopback-only operator console for the dedicated reserve-lab Helm release."""
import hmac
import json
import logging
import os
from runpy import run_path
import subprocess
import sys
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from delivery import publish, sync
from traces import measured_trace

import uvicorn
import yaml
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "apps/demo-api"))
from app.decision import RecommendationInput, recommend
from app.validation import summary, validate
from studio.rex_api import router
from studio.fansy_flow import STORE, check_cadence, check_snapshot, compare_candidate, measure as measure_fansy, snapshot

LAB = "reserve-lab"
CONFIG = str(ROOT / ".local/witness.kubeconfig")
KUBE = ["kubectl", "--kubeconfig", CONFIG, "--context", "kind-witness", "-n", "demo"]
HELM = [str(ROOT / ".tools/helm.exe"), "--kubeconfig", CONFIG, "--kube-context", "kind-witness", "-n", "demo"]
RUNS = ROOT / ".local/studio-runs"
RUNS.mkdir(parents=True, exist_ok=True)
LOCK = threading.Lock()
STATE = RUNS / "current.json"
FANSY_LINK = RUNS / "fansy-link.json"
app = FastAPI(docs_url=None, redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
app.mount("/assets", StaticFiles(directory=Path(__file__).parent / "assets"), name="assets")
app.include_router(router)
EXPERIENCE = ROOT / "frontend/dist"
if (EXPERIENCE / "index.html").exists():
    app.mount("/experience", StaticFiles(directory=EXPERIENCE, html=True), name="experience")


def now():
    return datetime.now(timezone.utc).isoformat()


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def state():
    return read(STATE) if STATE.exists() else {"phase": "ready"}


def update(phase, **fields):
    value = {**state(), **fields, "phase": phase, "updated": now()}
    temporary = STATE.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2), encoding="utf-8")
    os.replace(temporary, STATE)


def execute(parts, timeout=180):
    result = subprocess.run(list(map(str, parts)), cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout or "Command failed")[-1500:])
    return result.stdout.strip()


def protect(request):
    token = read(ROOT / ".local/access.json")["FINOPS_REVIEWER_TOKEN"]
    if not hmac.compare_digest(request.headers.get("Authorization", "").encode(), ("Bearer "+token).encode()):
        raise HTTPException(403, "Enter the reviewer token from .local/access.json to control the lab.")


def traffic(folder, name, duration, release=LAB, scenario="work.js"):
    ip = execute(KUBE + ["get", "svc", release, "-o", "jsonpath={.spec.clusterIP}"])
    start = now()
    execute(["docker", "run", "--rm", "--network", "container:witness-control-plane",
             "-e", "BASE_URL=http://"+ip, "-e", "DURATION="+duration, "-v", str(ROOT/"load")+":/scripts:ro",
             "-v", str(folder)+":/results", "grafana/k6:0.56.0", "run", "--quiet", "--summary-export",
             "/results/"+name+".json", "/scripts/" + scenario], timeout=550)
    raw = read(folder/(name+".json"))
    results = summary(raw)
    rate = raw["metrics"]["http_reqs"].get("rate")
    if isinstance(rate, (int, float)):
        results["throughput"] = rate
    return results, {"start": start, "end": now(), "release": release}


def upgrade(values):
    execute(HELM + ["upgrade", "--install", LAB, "charts/demo-app", "-f", values, "--atomic", "--timeout", "120s"])


def reconnect_store_forward(release):
    if release != STORE:
        return
    # kubectl port-forward stops when Kubernetes replaces its selected pod.
    launcher = run_path(str(ROOT / "scripts/start-studio.py"))
    command = launcher["KUBE"] + ["-n", "demo", "port-forward", "svc/fansy", "8000:80"]
    try:
        launcher["ensure"]("http://127.0.0.1:8000/api/store/catalog", command, "fansy")
    except (SystemExit, OSError) as error:
        logging.getLogger(__name__).warning("The local Fansy port-forward needs attention: %s", error)


def measure(identity):
    folder = RUNS / identity
    try:
        folder.mkdir()
        (folder/"chart-defaults.yaml").write_bytes((ROOT/"charts/demo-app/values.yaml").read_bytes())
        image = execute(KUBE + ["get", "deployment", "witness-app", "-o", "jsonpath={.spec.template.spec.containers[0].image}"])
        repository, tag = image.rsplit(":", 1)
        settings = {"image": {"repository": repository, "tag": tag}, "monitoring": {"enabled": True},
                    "auth": {"existingSecret": "finops-access"}, "vpa": {"enabled": True},
                    "resources": {"requests": {"cpu": "500m", "memory": "512Mi"}, "limits": {"cpu": "500m", "memory": "512Mi"}}}
        baseline = folder/"baseline.yaml"
        baseline.write_text(yaml.safe_dump(settings))
        upgrade(baseline)
        deployed = json.loads(execute(KUBE + ["get", "deployment", LAB, "-o", "json"]))
        if deployed["spec"]["template"]["spec"]["containers"][0]["resources"]["requests"] != settings["resources"]["requests"]:
            raise RuntimeError("The live requests differ from the declared lab baseline.")
        update("observing", started=now(), note="Generating 10 requests per second for seven minutes.")
        traffic(folder, "observation-load", "7m")
        observation = folder/"observation.json"
        execute([sys.executable, "scripts/collect-observations.py", "--kubeconfig", CONFIG, "--context", "kind-witness",
                 "--workload", LAB, "--hours", "0.1", "--representative", "--output", observation])
        decision = recommend(RecommendationInput(**read(observation)["recommendation_input"]))
        if not decision["approved_for_test"]:
            update("blocked", note=decision["reason"], decision=decision)
            return
        candidate = decision["candidate"]
        settings["resources"]["requests"] = {"cpu": str(candidate["cpu_millicores"])+"m", "memory": str(candidate["memory_mib"])+"Mi"}
        candidate_file = folder/"candidate.yaml"
        candidate_file.write_text(yaml.safe_dump(settings))
        update("testing", note="Comparing two 2-minute runs at 10 requests per second.", decision=decision)
        execute([sys.executable, "scripts/validate-candidate.py", "--kubeconfig", CONFIG, "--context", "kind-witness",
                 "--cluster", "witness", "--release", LAB, "--candidate-values", candidate_file,
                 "--observation", observation, "--output", folder], timeout=620)
        report = read(folder/"validation.json")
        if not report["passed"] or not report.get("baseline_restored"):
            raise RuntimeError("Validation or baseline restoration failed.")
        update("review", note="The load test passed. Review the two Grafana windows and approve deployment.", report=report)
    except Exception as error:
        report_path = folder/"validation.json"
        evidence = read(report_path) if report_path.exists() else {}
        reason = evidence.get("error") or str(error)
        update("failed", note=reason, failed_validation=evidence)
    finally:
        LOCK.release()


def deploy(identity):
    folder = RUNS / identity
    try:
        current = state()
        report = current["report"]
        release = STORE if current.get("target") == STORE else LAB
        scenario = "fansy.js" if release == STORE else "work.js"
        if release == STORE:
            check_snapshot(current["cluster_before"], snapshot(KUBE, execute))
        deployment = json.loads(execute(KUBE + ["get", "deployment", release, "-o", "json"]))
        current_requests = deployment["spec"]["template"]["spec"]["containers"][0]["resources"]["requests"]
        recorded = yaml.safe_load((folder/"baseline.yaml").read_text())
        live_image = deployment["spec"]["template"]["spec"]["containers"][0]["image"]
        if live_image != "{repository}:{tag}".format(**recorded["image"]):
            raise RuntimeError("The tested image changed. Start a fresh run.")
        if current_requests != recorded["resources"]["requests"]:
            raise RuntimeError("The baseline changed. Start a fresh run.")
        baseline_revision, revision = publish(folder, ROOT, execute, release)
        try:
            sync(revision, folder, ROOT, execute, release)
            deployed = json.loads(execute(KUBE + ["get","deployment",release,"-o","json"]))
            live = deployed["spec"]["template"]["spec"]["containers"][0]["resources"]["requests"]
            if live != yaml.safe_load((folder/"candidate.yaml").read_text())["resources"]["requests"]:
                raise RuntimeError("The running deployment differs from the approved requests.")
            reconnect_store_forward(release)
            check, window = traffic(folder, "deployed-"+uuid.uuid4().hex[:8], report["duration"], release, scenario)
            validate(report["baseline"], check, report["resources"])
            if release == STORE:
                check_cadence(report["baseline"], check)
        except Exception as error:
            sync(baseline_revision, folder, ROOT, execute, release)
            reconnect_store_forward(release)
            update("restored", note=f"Deployment check failed. Argo restored the baseline. {error}",
                   baseline_revision=baseline_revision, revision=revision, verification=None)
            (folder/"receipt.json").write_text(json.dumps(state(),indent=2))
            return
        cluster_after = snapshot(KUBE, execute) if release == STORE else None
        update("complete", note=f"Candidate deployed and verified on {release}.", verification=check, verification_window=window,
               revision=revision, baseline_revision=baseline_revision, cluster_after=cluster_after)
        (folder/"receipt.json").write_text(json.dumps(state(),indent=2))
    except Exception as error:
        update("failed", note=str(error))
    finally:
        LOCK.release()


def rollback(identity):
    folder = RUNS / identity
    try:
        current = state()
        release = STORE if current.get("target") == STORE else LAB
        sync(current["baseline_revision"],folder,ROOT,execute,release)
        live = json.loads(execute(KUBE + ["get", "deployment", release, "-o", "json"]))
        expected = yaml.safe_load((folder/"baseline.yaml").read_text())["resources"]["requests"]
        if live["spec"]["template"]["spec"]["containers"][0]["resources"]["requests"] != expected:
            raise RuntimeError("The running requests differ from the baseline revision.")
        reconnect_store_forward(release)
        check, window = traffic(folder,"rollback-verification","30s",release,"fansy.js" if release == STORE else "work.js")
        validate(check,check,current["report"]["resources"])
        update("restored",note="Git baseline restored and verified under load.",rollback_check=check,rollback_window=window)
        (folder/"receipt.json").write_text(json.dumps(state(),indent=2))
    except Exception as error:
        update("failed",note=str(error))
    finally:
        LOCK.release()


@app.post("/api/rollback/{identity}")
def restore(identity: str, request: Request):
    protect(request)
    if not LOCK.acquire(False):
        raise HTTPException(409,"A run is active.")
    current = state()
    if current.get("id") != identity or current["phase"] != "complete":
        LOCK.release()
        raise HTTPException(409,"Only the current deployed run can be restored.")
    update("restoring",note="Syncing the baseline Git revision and checking performance.")
    threading.Thread(target=rollback,args=(identity,),daemon=True).start()
    return state()


@app.get("/")
def home():
    return RedirectResponse("/experience/" if (EXPERIENCE / "index.html").exists() else "/lab")


@app.get("/lab")
def lab():
    return FileResponse(Path(__file__).parent/"index.html")


@app.get("/api/session")
def session():
    return state()


@app.get("/api/fansy/connection")
def fansy_connection():
    return read(FANSY_LINK) if FANSY_LINK.exists() else {"connected": False}


@app.post("/api/fansy/connect")
def connect_fansy(request: Request):
    protect(request)
    try:
        live = snapshot(KUBE, execute)
        check_snapshot(live, live)
    except (RuntimeError, KeyError, OSError, subprocess.TimeoutExpired) as error:
        raise HTTPException(503, str(error)) from error
    value = {"connected": True, "context": "kind-witness", "namespace": "demo", "deployment": STORE,
             "connected_at": now(), "cluster": live}
    temporary = FANSY_LINK.with_name("fansy-link-" + uuid.uuid4().hex + ".tmp")
    temporary.write_text(json.dumps(value), encoding="utf-8")
    os.replace(temporary, FANSY_LINK)
    return value


@app.get("/api/fansy/cluster")
def fansy_cluster():
    try:
        return snapshot(KUBE, execute)
    except (RuntimeError, KeyError, OSError, subprocess.TimeoutExpired) as error:
        raise HTTPException(503, str(error)) from error


def fansy_worker(identity, previous=None):
    try:
        folder = RUNS / identity
        if previous:
            compare_candidate(folder, KUBE, HELM, execute, traffic, update, previous["cluster_before"],
                              previous["decision"], previous["report"]["observation"], "retest-"+uuid.uuid4().hex[:8]+"-")
        else:
            measure_fansy(ROOT, folder, KUBE, HELM, execute, traffic, update)
    except Exception as error:
        update("failed", note=str(error))
    finally:
        LOCK.release()


@app.post("/api/fansy/start")
def start_fansy(request: Request):
    protect(request)
    if not FANSY_LINK.exists():
        raise HTTPException(409, "Connect Fansy in the Reserve workspace first.")
    if not LOCK.acquire(False):
        raise HTTPException(409, "An experiment is already running.")
    try:
        live = snapshot(KUBE, execute)
        check_snapshot(live, live)
        if live["uid"] != read(FANSY_LINK)["cluster"]["uid"]:
            raise HTTPException(409, "Fansy was replaced. Reconnect the live deployment in Reserve.")
        identity = uuid.uuid4().hex
        update("connecting", id=identity, target=STORE, started=now(), note="Capturing the live Fansy requests.",
               decision=None, report=None, verification=None, revision=None, baseline_revision=None,
               verification_window=None, rollback_check=None, rollback_window=None, failed_validation=None,
               cluster_before=None, cluster_candidate=None, cluster_after=None)
        threading.Thread(target=fansy_worker, args=(identity,), daemon=True).start()
        return state()
    except Exception:
        LOCK.release()
        raise


@app.post("/api/fansy/retest")
def retest_fansy(request: Request):
    protect(request)
    if not LOCK.acquire(False):
        raise HTTPException(409, "An experiment is already running.")
    previous = state()
    if previous.get("target") != STORE or previous["phase"] not in ("review", "blocked") or not previous.get("report"):
        LOCK.release()
        raise HTTPException(409, "No Fansy comparison is available for a matched replay.")
    try:
        check_snapshot(previous["cluster_before"], snapshot(KUBE, execute))
        update("testing", report=None, note="Replaying matched tests with a check on actual traffic rates.")
        threading.Thread(target=fansy_worker, args=(previous["id"], previous), daemon=True).start()
        return state()
    except Exception:
        LOCK.release()
        raise


@app.get("/api/reference")
def reference():
    path = ROOT/".local/final-delivery/result.json"
    if not path.exists():
        raise HTTPException(404, "No verified reference run available")
    report = read(path)
    return {key: report[key] for key in ("resources","windows","baseline","candidate","estimated_cost","created_at","workload")}


@app.get("/api/trace/{source}/{metric}")
def trace(source: str, metric: str):
    if source not in ("reference","lab") or metric not in ("cpu","memory","latency"):
        raise HTTPException(404)
    report = reference() if source == "reference" else state().get("report")
    if not report:
        raise HTTPException(404,"Measurements pending")
    workload = "witness-app" if source == "reference" else LAB
    try:
        return {phase: measured_trace(report["windows"][phase].get("release",workload),metric,
                report["windows"][phase]["start"],report["windows"][phase]["end"])
                for phase in ("baseline","candidate")}
    except (OSError, ValueError, KeyError):
        raise HTTPException(503,"Historical telemetry unavailable")


@app.post("/api/start")
def start(request: Request):
    protect(request)
    if not LOCK.acquire(False):
        raise HTTPException(409,"A run is active.")
    identity = uuid.uuid4().hex
    update("connecting", id=identity, target=LAB, started=now(), note="Preparing the dedicated lab baseline.",
           decision=None, report=None, verification=None, revision=None, baseline_revision=None,
           verification_window=None, rollback_check=None, rollback_window=None, failed_validation=None,
           cluster_before=None, cluster_candidate=None, cluster_after=None)
    threading.Thread(target=measure,args=(identity,),daemon=True).start()
    return state()


@app.post("/api/approve/{identity}")
def approve(identity: str, request: Request):
    protect(request)
    if not LOCK.acquire(False):
        raise HTTPException(409, "A run is active.")
    current = state()
    retry_delivery = current["phase"] == "failed" and bool((current.get("report") or {}).get("passed"))
    if current.get("id") != identity or not (current["phase"] in ("review", "restored") or retry_delivery):
        LOCK.release()
        raise HTTPException(409, "Select the current validated run.")
    if not (current.get("report") or {}).get("passed"):
        LOCK.release()
        raise HTTPException(409, "Only a passing comparison can be applied.")
    if current.get("target") == STORE:
        try:
            check_cadence(current["report"]["baseline"], current["report"]["candidate"])
        except ValueError as error:
            LOCK.release()
            raise HTTPException(409, str(error)) from error
    age = datetime.now(timezone.utc) - datetime.fromisoformat(current["report"]["created_at"])
    if age.total_seconds() > 86400:
        LOCK.release()
        raise HTTPException(409, "The evidence expired. Start a fresh run.")
    update("deploying", note="Applying the approved requests and checking recovery under load.")
    threading.Thread(target=deploy,args=(identity,),daemon=True).start()
    return state()


if __name__ == "__main__":
    if state()["phase"] in ("connecting","observing","testing","deploying","restoring"):
        update("interrupted", note="The studio restarted during this run. Start again to restore a clean baseline.")
    uvicorn.run(app, host="127.0.0.1", port=8010)
