"""REX. Connect to a cluster, measure Kubernetes requests, or prepare an Argo-tracked PR."""

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "apps/demo-api")]

from app.validation import summary, validate_performance
from studio.rex import analyze, argo_status, inventory, profiles
from studio.rex_git import proposal, select_requests


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def connection(parser):
    parser.add_argument("--context", required=True)
    parser.add_argument("--namespace", required=True)
    parser.add_argument("--profile", choices=("default", "witness"), default="default")


def measurement(parser):
    connection(parser)
    parser.add_argument("--workload", required=True)
    parser.add_argument("--container", required=True)
    parser.add_argument("--hours", type=float, default=24)
    parser.add_argument("--prometheus-port", type=int, default=9090)


def main():
    parser = argparse.ArgumentParser(prog="rex", description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("contexts", help="List kubeconfig contexts")
    commands.add_parser("token", help="Copy the local REX browser access token")
    connection(commands.add_parser("connect", help="Verify access and list Deployment containers"))
    measurement(commands.add_parser("analyze", help="Measure current pod demand with Prometheus"))
    status = commands.add_parser("status", help="Read Argo CD sync, health and revision")
    connection(status)
    status.add_argument("--argo-app", required=True)
    pr = commands.add_parser("propose", help="Preview or submit a pull request")
    measurement(pr)
    pr.add_argument("--repo", required=True, help="Local Git checkout with the GitHub origin")
    pr.add_argument("--manifest", required=True, help="Path in the repository watched by Argo CD")
    pr.add_argument("--mode", default="manifest", choices=("manifest", "helm"))
    pr.add_argument("--argo-app", required=True)
    pr.add_argument("--argo-namespace", default="argocd")
    pr.add_argument("--base", default="main")
    pr.add_argument("--cpu", help="Optional reviewed CPU request, such as 300m")
    pr.add_argument("--memory", help="Optional reviewed memory request, such as 384Mi")
    pr.add_argument("--baseline")
    pr.add_argument("--candidate")
    pr.add_argument("--submit", action="store_true", help="Push a branch and create a GitHub pull request")
    args = parser.parse_args()
    if args.action == "token":
        from studio.rex_api import access_token
        value = access_token()
        if os.name == "nt":
            import subprocess
            subprocess.run(["clip.exe"], input=value, text=True, check=True)
            print("REX access token copied.")
        else:
            print(value)
        return
    if args.action == "contexts":
        result = list(profiles())
    elif args.action == "connect":
        result = inventory(args.context, args.namespace, args.profile)
    elif args.action == "status":
        result = argo_status(args.context, args.profile, args.namespace, args.argo_app)
    else:
        result = analyze(args.context, args.namespace, args.profile, args.workload,
                         args.container, args.hours, args.prometheus_port)
        if args.action == "propose":
            select_requests(result, args.cpu, args.memory)
            evidence = None
            if bool(args.baseline) != bool(args.candidate):
                raise ValueError("Supply both k6 reports to include comparison evidence.")
            if args.baseline:
                b, a = summary(read(args.baseline)), summary(read(args.candidate))
                validate_performance(b, a)
                evidence = {"baseline": b, "candidate": a}
            argo = argo_status(args.context, args.profile, args.argo_namespace, args.argo_app)
            result = proposal(result, argo, args.repo, args.manifest, args.mode, args.base, args.submit, evidence)
            print(result["diff"], end="")
            if result.get("url"):
                print(result["url"])
            return
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError, KeyError, OSError) as error:
        raise SystemExit(f"REX: {error}") from error
