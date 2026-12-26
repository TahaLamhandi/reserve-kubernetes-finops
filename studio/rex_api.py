"""Loopback API for the REX browser console."""

import hmac
import json
import math
import secrets
from difflib import unified_diff
from subprocess import TimeoutExpired
from typing import Literal

import yaml

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.validation import summary, validate_performance
from studio.rex import ROOT, analyze, argo_status, inventory, profiles, topology
from studio.rex_git import change_requests, github_repo, select_requests


def access_token():
    credentials = ROOT / ".local/access.json"
    if credentials.exists():
        return json.loads(credentials.read_text(encoding="utf-8-sig"))["FINOPS_REVIEWER_TOKEN"]
    path = ROOT / ".local/rex-token"
    path.parent.mkdir(exist_ok=True)
    token = secrets.token_urlsafe(32)
    try:
        with path.open("x", encoding="utf-8") as stream:
            stream.write(token)
        return token
    except FileExistsError:
        return path.read_text(encoding="utf-8").strip()


def authenticate(request: Request):
    expected = ("Bearer " + access_token()).encode()
    if not hmac.compare_digest(request.headers.get("Authorization", "").encode(), expected):
        raise HTTPException(403, "Copy your local access token with rex token.")


router = APIRouter(prefix="/api/rex", dependencies=[Depends(authenticate)])


class Cluster(BaseModel):
    context: str = Field(max_length=253)
    namespace: str = Field(max_length=253)
    profile: str = Field(pattern=r"^(default|witness)$")


class Measurement(Cluster):
    workload: str = Field(max_length=253)
    container: str = Field(max_length=253)
    hours: float = Field(default=24, ge=.1, le=168)
    prometheus_port: int = Field(default=9090, ge=1, le=65535)


class Status(Cluster):
    application: str = Field(max_length=253)
    workload: str | None = Field(default=None, max_length=253)
    workload_namespace: str | None = Field(default=None, max_length=253)


class Topology(Cluster):
    workload: str | None = Field(default=None, max_length=253)


class Preview(Measurement):
    manifest: str = Field(min_length=1, max_length=250_000)
    mode: Literal["manifest", "helm"]
    cpu: str | None = Field(default=None, max_length=32)
    memory: str | None = Field(default=None, max_length=32)


class Comparison(BaseModel):
    baseline: dict
    candidate: dict


def run(action, *args):
    try:
        return action(*args)
    except (RuntimeError, ValueError, OSError, KeyError, TimeoutExpired, yaml.YAMLError) as error:
        raise HTTPException(422, str(error)) from error


@router.get("/contexts")
def contexts():
    return run(lambda: list(profiles()))


@router.post("/connect")
def connect(cluster: Cluster):
    return run(inventory, cluster.context, cluster.namespace, cluster.profile)


@router.post("/topology")
def read_topology(data: Topology):
    return run(topology, data.context, data.namespace, data.profile, data.workload)


@router.post("/analyze")
def measure(data: Measurement):
    return run(analyze, data.context, data.namespace, data.profile, data.workload, data.container,
               data.hours, data.prometheus_port)


@router.post("/status")
def status(cluster: Status):
    report = run(argo_status, cluster.context, cluster.profile, cluster.namespace, cluster.application)
    managed = {"kind": "Deployment", "name": cluster.workload, "namespace": cluster.workload_namespace}
    try:
        github = bool(github_repo(report["source"].get("repoURL", ""))) and not report["multi_source"]
    except ValueError:
        github = False
    return {**{k: report[k] for k in ("name", "automated", "sync", "health", "revision", "last_sync", "operation", "target")},
            "manages_workload": managed in report["managed"], "namespace": cluster.namespace, "github_source": github}


@router.post("/compare")
def compare(data: Comparison):
    try:
        baseline, candidate = summary(data.baseline), summary(data.candidate)
    except (KeyError, ValueError, TypeError) as error:
        raise HTTPException(422, "Both files must be k6 summary exports with request count, p95 and failure metrics.") from error
    for raw, measurements in ((data.baseline, baseline), (data.candidate, candidate)):
        if any(type(value) not in (int, float) or not math.isfinite(value) for value in measurements.values()):
            raise HTTPException(422, "The imported k6 summary contains invalid metric values.")
        rate = raw["metrics"]["http_reqs"].get("rate")
        if type(rate) in (int, float) and math.isfinite(rate) and rate >= 0:
            measurements["throughput"] = rate
    try:
        validate_performance(baseline, candidate)
    except (ValueError, TypeError) as error:
        return {"baseline": baseline, "candidate": candidate, "passed": False, "reason": str(error)}
    return {"baseline": baseline, "candidate": candidate, "passed": True}


@router.post("/preview")
def preview(data: Preview):
    report = measure(data)
    run(select_requests, report, data.cpu, data.memory)
    adjusted = run(change_requests, data.manifest, report, data.mode)
    diff = unified_diff(data.manifest.splitlines(), adjusted.splitlines(), fromfile="Current YAML",
                        tofile="Proposed YAML", lineterm="")
    return {"diff": "\n".join(diff)}
