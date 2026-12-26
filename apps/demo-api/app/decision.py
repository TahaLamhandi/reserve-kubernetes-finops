"""Conservative, advisory resource sizing from observed workload samples."""

from math import ceil
from datetime import datetime, timezone
from typing import Literal
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class FiniteModel(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)


class Sample(FiniteModel):
    observed_at: AwareDatetime
    cpu_millicores: float = Field(ge=0)
    memory_mib: float = Field(ge=0)


class RecommendationInput(FiniteModel):
    schema_version: Literal[1] = 1
    namespace: str = Field(default="demo", pattern=r"^[a-z0-9][a-z0-9-]*$")
    workload: str = Field(min_length=1)
    samples: list[Sample] = Field(max_length=10000)
    observed_requests: int = Field(default=0, ge=0)
    representative: bool = False
    current_cpu_millicores: int = Field(gt=0)
    current_memory_mib: int = Field(gt=0)
    p95_latency_ms: float = Field(ge=0)
    latency_slo_ms: float = Field(gt=0)
    error_rate: float = Field(ge=0, le=1)
    error_rate_slo: float = Field(ge=0, le=1)
    cpu_price_per_core_hour: float = Field(ge=0)
    memory_price_per_gib_hour: float = Field(ge=0)
    vpa_cpu_millicores: int | None = Field(default=None, gt=0)
    vpa_memory_mib: int | None = Field(default=None, gt=0)


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    return ordered[ceil(fraction * len(ordered)) - 1]


def recommend(data: RecommendationInput, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    def reject(reason):
        return {"schema_version": 1, "workload": data.workload,
                "namespace": data.namespace, "approved_for_test": False, "reason": reason,
                "evidence": {"sample_count": len(data.samples), "requests": data.observed_requests,
                             "representative_confirmed": data.representative}}
    if len(data.samples) < 20:
        return reject("At least 20 samples are required.")
    stamps = sorted(s.observed_at for s in data.samples)
    if len(set(stamps)) != len(stamps):
        return reject("Sample timestamps must be unique.")
    if (now - stamps[-1]).total_seconds() > 180 or (stamps[-1] - now).total_seconds() > 30:
        return reject("Latest sample is stale or in the future.")
    if (now - stamps[0]).total_seconds() > 86400:
        return reject("Samples must come from the last 24 hours.")
    span = (stamps[-1] - stamps[0]).total_seconds()
    if span < 300 or any((b - a).total_seconds() > 120 for a, b in zip(stamps, stamps[1:])):
        return reject("At least five minutes of continuous observations are required; gaps must not exceed two minutes.")
    if data.observed_requests < 100 or not data.representative:
        return reject("At least 100 requests and operator confirmation of representative traffic are required.")
    if data.p95_latency_ms >= data.latency_slo_ms or data.error_rate >= data.error_rate_slo:
        return reject("The baseline violates an SLO.")

    cpu_peak = percentile([s.cpu_millicores for s in data.samples], 0.95)
    memory_peak = percentile([s.memory_mib for s in data.samples], 0.95)
    # Keep 30% CPU and 25% memory headroom; VPA is a lower bound when present.
    cpu = max(50, ceil(cpu_peak * 1.30), ceil(max(s.cpu_millicores for s in data.samples) * 1.05),
              ceil(data.current_cpu_millicores * 0.5), data.vpa_cpu_millicores or 0)
    memory = max(64, ceil(memory_peak * 1.25), ceil(max(s.memory_mib for s in data.samples) * 1.10),
                 ceil(data.current_memory_mib * 0.5), data.vpa_memory_mib or 0)
    if cpu > data.current_cpu_millicores or memory > data.current_memory_mib:
        return {**reject("Required headroom or VPA minimum exceeds current requests; review capacity before reducing resources."),
                "required_requests": {"cpu_millicores": cpu, "memory_mib": memory},
                "observed_p95": {"cpu_millicores": cpu_peak, "memory_mib": memory_peak}}
    before = data.current_cpu_millicores / 1000 * data.cpu_price_per_core_hour + data.current_memory_mib / 1024 * data.memory_price_per_gib_hour
    after = cpu / 1000 * data.cpu_price_per_core_hour + memory / 1024 * data.memory_price_per_gib_hour
    changed = cpu < data.current_cpu_millicores or memory < data.current_memory_mib
    worthwhile = before > 0 and (before - after) / before >= 0.05
    return {
        "schema_version": 1,
        "namespace": data.namespace,
        "workload": data.workload,
        "approved_for_test": changed and worthwhile,
        "reason": "Candidate requires load testing and human approval." if changed and worthwhile else "No material safe reduction found.",
        "candidate": {"cpu_millicores": cpu, "memory_mib": memory},
        "observed_p95": {"cpu_millicores": cpu_peak, "memory_mib": memory_peak},
        "estimated_hourly_savings": round(max(0, before - after), 6),
        "cost": {"basis": "illustrative resource reservation estimate; not a cloud bill",
                 "before_hourly": before, "after_hourly": after,
                 "savings_percent": round((before - after) / before * 100, 2) if before else 0,
                 "estimated_monthly_savings": round(max(0, before - after) * 730, 4)},
        "evidence": {"sample_count": len(stamps), "window_seconds": span,
                     "latest_sample": stamps[-1].isoformat(), "requests": data.observed_requests,
                     "representative_confirmed": data.representative},
        "policy": {"cpu_headroom_percent": 30, "memory_headroom_percent": 25,
                   "maximum_reduction_percent": 50, "minimum_savings_percent": 5,
                   "peak_guard": "105% of max CPU and 110% of max memory; VPA minimums preserved"},
    }
