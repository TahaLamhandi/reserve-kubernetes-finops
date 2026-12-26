"""Shared load gates used by the API and the local/CI runner."""
import math


def validate_performance(baseline, candidate):
    for name, measurement in (("Baseline", baseline), ("Candidate", candidate)):
        for key in ("latency", "errors", "requests", "dropped"):
            value = measurement[key]
            if not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
                raise ValueError(f"{name} has invalid {key}")
        if measurement["requests"] < 100:
            raise ValueError(f"{name} needs at least 100 requests")
        if measurement["latency"] >= 500 or measurement["errors"] >= 0.01:
            raise ValueError(f"{name} violates the SLO")
        if measurement["dropped"] > 0:
            raise ValueError(f"{name} could not sustain the requested load")
    if candidate["requests"] < baseline["requests"] * 0.99:
        raise ValueError("Candidate served less than 99% of baseline traffic")
    if candidate["latency"] > baseline["latency"] * 1.10:
        raise ValueError("Candidate latency regressed by more than 10%")


def validate(baseline, candidate, resources, cpu_price=0.031611, memory_price=0.004237):
    validate_performance(baseline, candidate)
    if len(resources) != 4 or any(not math.isfinite(v) or v <= 0 for v in resources):
        raise ValueError("Four finite positive resource requests are required")
    baseline_cpu, baseline_memory, candidate_cpu, candidate_memory = resources
    if candidate_cpu > baseline_cpu or candidate_memory > baseline_memory:
        raise ValueError("Candidate increases a request")
    if candidate_cpu == baseline_cpu and candidate_memory == baseline_memory:
        raise ValueError("Candidate does not reduce a request")
    if any(not math.isfinite(price) or price < 0 for price in (cpu_price, memory_price)):
        raise ValueError("Prices must be finite and nonnegative")
    before = baseline_cpu / 1000 * cpu_price + baseline_memory / 1024 * memory_price
    after = candidate_cpu / 1000 * cpu_price + candidate_memory / 1024 * memory_price
    if before <= 0 or (before - after) / before < 0.05:
        raise ValueError("Candidate must save at least 5% of estimated reservation cost")


def summary(report):
    result = report["metrics"]
    return {"latency": result["http_req_duration"]["p(95)"],
            "errors": result["http_req_failed"]["value"],
            "requests": result["http_reqs"]["count"],
            "dropped": result.get("dropped_iterations", {}).get("count", 0)}
