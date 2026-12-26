"""Run the Fansy traffic experiment and wait until its evidence is ready."""

import json
import sys
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8010"


def request(path, method="GET", token=None):
    headers = {"Authorization": "Bearer " + token} if token else {}
    try:
        with urlopen(Request(BASE + path, headers=headers, method=method), timeout=25) as response:
            return json.load(response)
    except HTTPError as error:
        raise RuntimeError(json.load(error).get("detail", error.reason)) from error


def main():
    token = json.loads((ROOT / ".local/access.json").read_text(encoding="utf-8-sig"))["FINOPS_REVIEWER_TOKEN"]
    current = request("/api/session")
    if current.get("target") != "fansy" or current["phase"] not in ("connecting", "observing", "testing"):
        current = request("/api/fansy/start", method="POST", token=token)
    identity = current["id"]
    print(f"Fansy · experiment {identity[:8]} · 10 shopping requests/s", flush=True)
    last = None
    while current["id"] == identity:
        marker = (current["phase"], current["note"])
        if marker != last:
            print(f"{current['phase'].upper():<12} {current['note']}", flush=True)
            last = marker
        if current["phase"] not in ("connecting", "observing", "testing"):
            print("Results: http://localhost:8010/lab#evidence", flush=True)
            return 0 if current["phase"] in ("review", "deploying", "complete") else 1
        time.sleep(3)
        current = request("/api/session")
    raise RuntimeError("The active experiment changed. Open the Lab to check its status.")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (RuntimeError, OSError, ValueError) as error:
        raise SystemExit(f"Fansy experiment: {error}") from error
