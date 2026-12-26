"""Open a loopback-only, read-only Headlamp view of the Fansy demo cluster."""

import argparse
import runpy
import subprocess
import webbrowser
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
NAMESPACE = "reserve-visualizer"
HEADLAMP = "http://localhost:8081"
CLUSTER_MAP = HEADLAMP + "/c/kind-witness/map?namespace=demo&group=namespace"
CHART_VERSION = "0.46.0"
launcher = runpy.run_path(str(ROOT / "scripts/start-studio.py"))
KUBE = launcher["KUBE"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--no-clipboard", action="store_true")
    args = parser.parse_args()

    service = subprocess.check_output(
        KUBE + ["-n", NAMESPACE, "get", "service", "headlamp", "--ignore-not-found", "-o", "name"],
        cwd=ROOT, text=True,
    )
    if not service.strip():
        subprocess.run([
            str(ROOT / ".tools/helm.exe"), "--kubeconfig", KUBE[2], "--kube-context", KUBE[4],
            "upgrade", "--install", "headlamp", "headlamp", "--repo", "https://kubernetes-sigs.github.io/headlamp/",
            "--version", CHART_VERSION, "--namespace", NAMESPACE, "--create-namespace",
            "--set", "clusterRoleBinding.create=false", "--set", "automountServiceAccountToken=true",
            "--set", "config.inClusterContextName=kind-witness", "--wait", "--timeout", "150s",
        ], cwd=ROOT, check=True)
    subprocess.run(KUBE + ["apply", "-f", "kind/reserve-visualizer.yaml"],
                   cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
    launcher["ensure"]("http://127.0.0.1:8081/", KUBE + [
        "-n", NAMESPACE, "port-forward", "--address", "127.0.0.1", "service/headlamp", "8081:80",
    ], "headlamp")
    print(f"Headlamp  {CLUSTER_MAP}")
    if not args.no_clipboard:
        token = subprocess.check_output(
            KUBE + ["-n", NAMESPACE, "create", "token", "reserve-viewer", "--duration=1h"],
            cwd=ROOT, text=True,
        ).strip()
        subprocess.run(["clip.exe"], input=token, text=True, check=True)
        print("A one-hour read-only token was copied. Paste it into Headlamp to sign in.")
    print("Explore the demo namespace map, then open Workloads > Deployments > fansy.")
    if not args.no_browser:
        webbrowser.open(CLUSTER_MAP)


if __name__ == "__main__":
    main()
