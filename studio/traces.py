"""Compare equal-duration real Prometheus windows aligned on elapsed test time."""
import json
import math
from datetime import datetime
from functools import lru_cache
from urllib.parse import urlencode
from urllib.request import urlopen


@lru_cache(maxsize=24)
def measured_trace(workload, metric, start, end):
    pod = f'namespace="demo",pod=~"{workload}-[a-z0-9]+-[a-z0-9]+",container="demo-api"'
    route = "/api/store/.*" if workload in ("fansy", "fansy-preview") else "/work"
    labels = f'namespace="demo",service="{workload}",route=~"{route}"'
    queries = {
        "cpu":f'sum(rate(container_cpu_usage_seconds_total{{{pod}}}[1m])) * 1000',
        "memory":f'sum(container_memory_working_set_bytes{{{pod}}}) / 1048576',
        "latency":f'1000 * histogram_quantile(0.95, sum by (le)(rate(demo_http_request_duration_seconds_bucket{{{labels}}}[1m])))'
    }
    origin = datetime.fromisoformat(start).timestamp()
    params = urlencode({"query":queries[metric],"start":origin,"end":datetime.fromisoformat(end).timestamp(),"step":"5s"})
    with urlopen("http://localhost:9090/api/v1/query_range?"+params,timeout=6) as response:
        result = json.load(response)["data"]["result"]
    return [[round(stamp-origin,1),round(float(value),3)] for stamp,value in (result[0]["values"] if result else []) if math.isfinite(float(value))]
