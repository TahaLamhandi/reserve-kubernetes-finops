"""Create local role credentials without putting tokens in process arguments."""
import argparse
import base64
import json
from pathlib import Path
import secrets
import subprocess


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--kubeconfig", required=True)
    parser.add_argument("--context", required=True)
    parser.add_argument("--namespace", default="demo")
    parser.add_argument("--secret", default="finops-access")
    args = parser.parse_args()
    path = Path(".local/access.json")
    if path.exists():
        values = json.loads(path.read_text(encoding="utf-8"))
    else:
        values = {"FINOPS_VIEWER_TOKEN": secrets.token_urlsafe(32), "FINOPS_REVIEWER_TOKEN": secrets.token_urlsafe(32)}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(values, indent=2), encoding="utf-8")
    manifest = {"apiVersion": "v1", "kind": "Secret", "metadata": {"name": args.secret, "namespace": args.namespace},
                "type": "Opaque", "data": {key: base64.b64encode(value.encode()).decode() for key, value in values.items()}}
    subprocess.run(["kubectl", "--kubeconfig", args.kubeconfig, "--context", args.context,
                    "apply", "-f", "-"], input=json.dumps(manifest), text=True, check=True)
    print(f"Credentials saved to {path}; tokens were not printed. Set auth.existingSecret={args.secret} in Helm.")


if __name__ == "__main__":
    main()
