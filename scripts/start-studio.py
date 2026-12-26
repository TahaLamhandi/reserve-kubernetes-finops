"""Open the studio and start any missing localhost endpoints."""
import argparse
import os
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
KUBE = ["kubectl", "--kubeconfig", ".local/witness.kubeconfig", "--context", "kind-witness"]


def ready(url):
    try:
        with urlopen(url, timeout=2) as response:
            return response.status == 200
    except OSError:
        return False


def ensure(url, arguments, name):
    if ready(url):
        return
    log_path = ROOT / ".local" / ("studio-" + name + ".log")
    with log_path.open("a") as log:
        process = subprocess.Popen(arguments, cwd=ROOT, stdout=log, stderr=log, stdin=subprocess.DEVNULL,
                                   creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    for attempt in range(40):
        time.sleep(.4)
        if ready(url):
            return
        if process.poll() is not None:
            break
    raise SystemExit(f"Could not start {name}. Check {log_path}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--terminal-only", action="store_true", help="Start REX without the witness cluster or demo port forwards")
    args = parser.parse_args()
    store = "witness-app"
    if not args.terminal_only:
        target = subprocess.run(KUBE + ["-n", "demo", "get", "service", "fansy", "--ignore-not-found", "-o", "name"],
                                cwd=ROOT, capture_output=True, text=True)
        if target.returncode == 0 and target.stdout.strip():
            store = "fansy"
    endpoints = [
        ("monitoring", "monitoring-kube-prometheus-prometheus", "9090:9090", "/-/ready"),
        ("monitoring", "monitoring-grafana", "3000:80", "/api/health"),
        ("demo", store, "8000:80", "/api/store/catalog" if store == "fansy" else "/healthz"),
    ]
    if not args.terminal_only:
        for namespace, service, ports, probe in endpoints:
            url = "http://127.0.0.1:" + ports.split(":")[0] + probe
            ensure(url, KUBE + ["-n", namespace, "port-forward", "svc/" + service, ports], service)
    ensure("http://127.0.0.1:8010/api/session", [sys.executable, "studio/server.py"], "console")
    print("Reserve http://localhost:8010 | Demo lab http://localhost:8010/lab")
    if not args.terminal_only:
        print("Project http://localhost:8000 | Grafana http://localhost:3000")
    if not args.no_browser:
        webbrowser.open("http://localhost:8010")
