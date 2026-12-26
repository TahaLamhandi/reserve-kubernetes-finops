"""Publish the lab's reviewed Helm values and ask the local Argo controller to sync them."""
import json
import time

import yaml


def publish(folder, root, run, release="reserve-lab"):
    repo = root/".local/gitops/repositories/finops.git"
    work = folder/"git"
    receipt = folder/"revisions.json"
    if receipt.exists():
        return json.loads(receipt.read_text())
    bare = ["git", "-c", f"safe.directory={repo}", "-C", repo]
    if not work.exists():
        # Docker Desktop can own the shared bare repo after reboot. Scope trust to this exact lab repo.
        bundle = folder/"source.bundle"
        run(bare+["bundle", "create", bundle, "main"])
        run(["git", "clone", "--branch", "main", "--single-branch", bundle, work])
    git = ["git", "-C", work, "-c", "user.name=Reserve Studio", "-c", "user.email=studio@localhost"]
    values = work/"charts/demo-app/studio.yaml"
    # The Git main branch carries the witness release's defaults. Keep the tested lab defaults.
    defaults = work/"charts/demo-app/values.yaml"
    tested_defaults = folder/"chart-defaults.yaml"
    if not tested_defaults.exists():
        tested_defaults.write_bytes((root/"charts/demo-app/values.yaml").read_bytes())
    defaults.write_bytes(tested_defaults.read_bytes())
    paths = ["charts/demo-app/studio.yaml", "charts/demo-app/values.yaml"]
    if release == "fansy":
        dashboard = "charts/demo-app/templates/dashboard.yaml"
        (work / dashboard).write_bytes((folder / "dashboard.yaml").read_bytes())
        paths.append(dashboard)
    revisions = []
    for stage in ("baseline", "candidate"):
        values.write_bytes((folder/(stage+".yaml")).read_bytes())
        run(git+["add", *paths])
        run(git+["commit","-m",f"{release}: {stage} for {folder.name}"])
        revisions.append(run(git+["rev-parse","HEAD"]))
    run(bare+["fetch", "--no-tags", work, "HEAD:refs/heads/studio-"+folder.name])
    receipt.write_text(json.dumps(revisions))
    return revisions


def sync(revision, folder, root, run, release="reserve-lab"):
    kube = ["kubectl","--kubeconfig",str(root/".local/witness.kubeconfig"),"--context","kind-witness","-n","argocd"]
    source = json.loads(run(kube+["get","application","witness-app","-o","json"]))["spec"]["source"]
    manifest = yaml.safe_load((root/"gitops/application.yaml").read_text())
    manifest["metadata"]["name"] = release
    manifest["spec"]["source"] = {"repoURL":source["repoURL"],"path":"charts/demo-app",
                                   "targetRevision":revision,"helm":{"releaseName":release,"valueFiles":["studio.yaml"]}}
    path = folder/"application.json"
    path.write_text(json.dumps(manifest))
    run(kube+["apply","-f",path])
    operation = {"operation":{"sync":{"revision":revision,"prune":False}}}
    patch = folder/"sync.json"
    patch.write_text(json.dumps(operation))
    run(kube+["patch","application",release,"--type=merge","--patch-file",patch])
    for attempt in range(60):
        status = json.loads(run(kube+["get","application",release,"-o","json"])).get("status",{})
        outcome = status.get("operationState",{})
        same = outcome.get("operation",{}).get("sync",{}).get("revision") == revision
        if same and outcome.get("phase") in ("Failed","Error"):
            raise RuntimeError(outcome.get("message","Argo sync failed"))
        synced = status.get("sync",{})
        if same and outcome.get("phase") == "Succeeded" and synced.get("status") == "Synced" and synced.get("revision") == revision and status.get("health",{}).get("status") == "Healthy":
            return
        time.sleep(2)
    raise RuntimeError("Argo did not report Healthy at the requested revision.")
