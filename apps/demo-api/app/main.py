from time import perf_counter
import hmac
import mimetypes
import os
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from starlette.responses import FileResponse, Response
from starlette.staticfiles import StaticFiles
from app.decision import RecommendationInput, recommend
from app import store
from app.validation import validate
from app.telemetry import overview
from app.fansy import router as fansy_router

app = FastAPI(title="FinOps demo application")
# The slim container does not ship a WebP media type mapping.
mimetypes.add_type("image/webp", ".webp")
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
app.include_router(fansy_router)
requests_total = Counter("demo_http_requests_total", "HTTP requests", ["method", "route", "status"])
request_duration = Histogram(
    "demo_http_request_duration_seconds", "HTTP request duration", ["method", "route"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5),
)


@app.middleware("http")
async def record_request(request: Request, call_next):
    if request.url.path == "/metrics":
        return await call_next(request)
    start = perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        route = request.scope.get("route")
        route_name = route.path if route else "unmatched"
        requests_total.labels(request.method, route_name, str(status)).inc()
        request_duration.labels(request.method, route_name).observe(perf_counter() - start)


@app.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


def authorize(request: Request, reviewer=False):
    scheme, _, supplied = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer":
        supplied = ""
    review_token = os.environ.get("FINOPS_REVIEWER_TOKEN", "")
    view_token = os.environ.get("FINOPS_VIEWER_TOKEN", "")
    if review_token and hmac.compare_digest(supplied.encode(), review_token.encode()):
        return "reviewer"
    if reviewer:
        if not review_token:
            raise HTTPException(503, "Configure FINOPS_REVIEWER_TOKEN to enable reviews")
        raise HTTPException(403, "Reviewer credential required")
    if not review_token and not view_token:
        return "local-viewer"
    if view_token and hmac.compare_digest(supplied.encode(), view_token.encode()):
        return "viewer"
    raise HTTPException(401, "Bearer credential required", headers={"WWW-Authenticate": "Bearer"})


@app.get("/", include_in_schema=False)
def storefront():
    return FileResponse(Path(__file__).parent / "static" / "fansy.html")


@app.get("/control-room", include_in_schema=False)
def dashboard():
    return FileResponse(Path(__file__).parent / "static" / "index.html")


@app.get("/api/status")
def status(request: Request):
    role = authorize(request)
    return {"role": role, "reviews_enabled": bool(os.environ.get("FINOPS_REVIEWER_TOKEN")),
            "cost_basis": "Estimated resource reservation cost; actual cloud savings require infrastructure changes."}


@app.post("/recommend")
def recommendation(data: RecommendationInput, request: Request) -> dict:
    actor = authorize(request)
    result = recommend(data)
    identity = store.create(data, result, actor)
    return {**result, "id": identity}


@app.get("/api/recommendations")
def recommendations(request: Request):
    authorize(request)
    return store.listing()


@app.get("/api/overview")
def live_overview(request: Request):
    authorize(request)
    return overview()


@app.get("/api/runs")
def pipeline_runs(request: Request):
    authorize(request)
    return store.runs()


@app.post("/api/recommendations/{identity}/deployment")
def deployment_result(identity: str, report: dict, request: Request):
    actor = authorize(request, reviewer=True)
    record = require_record(identity)
    if record["status"] != "approved":
        raise HTTPException(409, "Deployment evidence requires an approved recommendation")
    try:
        if report["resources"] != record["validation"]["resources"]:
            raise ValueError("Deployment resources differ from the approved validation")
        validate(report["baseline"], report["candidate"], report["resources"],
                 record["input"]["cpu_price_per_core_hour"], record["input"]["memory_price_per_gib_hour"])
        verification = report["verification"]
        validate(verification, verification, report["resources"], record["input"]["cpu_price_per_core_hour"], record["input"]["memory_price_per_gib_hour"])
        if report["workload"] != record["input"]["namespace"] + "/" + record["input"]["workload"] or report.get("passed") is not True:
            raise ValueError("A passing report for the approved workload is required")
        if not report["delivery"]["revision"]:
            raise ValueError("A deployment revision is required")
    except (KeyError, ValueError, TypeError) as error:
        raise HTTPException(422, str(error))
    return {"id": store.save_run(identity, report, actor)}


def require_record(identity):
    record = store.get(identity)
    if not record:
        raise HTTPException(404, "Recommendation not found")
    return record


@app.get("/api/recommendations/{identity}")
def recommendation_detail(identity: str, request: Request):
    authorize(request)
    return {**require_record(identity), "events": store.events(identity)}


@app.post("/api/recommendations/{identity}/validation")
def record_validation(identity: str, report: dict, request: Request):
    actor = authorize(request, reviewer=True)
    record = require_record(identity)
    if record["status"] != "proposed":
        raise HTTPException(409, "Only proposed recommendations can receive validation")
    try:
        created = datetime.fromisoformat(report["created_at"])
        age = (datetime.now(timezone.utc) - created).total_seconds()
        if not 0 <= age <= 86400:
            raise ValueError("Validation evidence must be from the last 24 hours")
        expected = [record["input"]["current_cpu_millicores"], record["input"]["current_memory_mib"],
                    record["result"]["candidate"]["cpu_millicores"], record["result"]["candidate"]["memory_mib"]]
        if report["resources"] != expected:
            raise ValueError("Validation resources do not match the recommendation")
        validate(report["baseline"], report["candidate"], report["resources"],
                 record["input"]["cpu_price_per_core_hour"], record["input"]["memory_price_per_gib_hour"])
        store.transition(identity, "proposed", "validated", actor, {"source": "reviewer-supplied load evidence"}, report)
    except (KeyError, TypeError, ValueError) as error:
        raise HTTPException(422, str(error))
    return require_record(identity)


@app.post("/api/recommendations/{identity}/{action}")
def review(identity: str, action: str, request: Request):
    actor = authorize(request, reviewer=True)
    record = require_record(identity)
    if action not in ("approve", "reject"):
        raise HTTPException(404, "Unknown review action")
    if action == "approve" and record["status"] != "validated":
        raise HTTPException(409, "Passing load validation is required before approval")
    if record["status"] not in ("proposed", "validated"):
        raise HTTPException(409, "This recommendation cannot be reviewed")
    if action == "approve":
        evidence_time = datetime.fromisoformat(record["validation"]["created_at"])
        if (datetime.now(timezone.utc) - evidence_time).total_seconds() > 86400:
            raise HTTPException(409, "Load validation expired; create a fresh recommendation")
    try:
        store.transition(identity, record["status"], "approved" if action == "approve" else "rejected",
                         actor, {"deployment": "Manual Git review and Argo CD sync are still required"})
    except ValueError as error:
        raise HTTPException(409, str(error))
    return require_record(identity)


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/work")
def work(iterations: int = Query(default=20_000, ge=1, le=500_000)) -> dict[str, int]:
    result = 0
    for number in range(iterations):
        result = (result + number * number) % 1_000_000_007
    return {"iterations": iterations, "result": result}
