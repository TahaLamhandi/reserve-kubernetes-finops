"""Prepare and optionally publish one reviewed values change through GitHub."""

import difflib
import re
import shutil
import tempfile
import uuid
from pathlib import Path, PurePosixPath

import yaml

from studio.rex import command, number


def github_repo(remote):
    match = re.fullmatch(r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)([\w.-]+/[\w.-]+)", remote)
    if not match:
        raise ValueError("The repository and Argo source must use a GitHub remote.")
    return match[1].removesuffix(".git").lower()


def select_requests(report, cpu=None, memory=None):
    for key, requested in (("cpu", cpu), ("memory", memory)):
        if requested is None:
            continue
        selected = number(requested, key)
        value = report["resources"][key]
        low, high = sorted((value["current"], value["proposed"]))
        if not low <= selected <= high or selected % 1:
            raise ValueError(f"Choose {key} between the current and proposed requests, using whole m or Mi units.")
        value["proposed"] = value["current"] if selected == value["current"] else int(selected)


def requests_node(content, report, mode):
    def field(node, key):
        matches = [value for name, value in getattr(node, "value", []) if name.value == key] if isinstance(node, yaml.MappingNode) else []
        if len(matches) > 1:
            raise ValueError(f"Duplicate YAML field {key}.")
        return next(iter(matches), None)

    def walk(node, *keys):
        for key in keys:
            node = field(node, key)
        return node

    docs = list(yaml.compose_all(content, Loader=yaml.SafeLoader))
    if mode == "helm":
        if len(docs) != 1:
            raise ValueError("Select a single Helm values document.")
        return walk(docs[0], "resources", "requests")
    targets = [doc for doc in docs if getattr(field(doc, "kind"), "value", "") == "Deployment"
               and getattr(walk(doc, "metadata", "name"), "value", "") == report["workload"]
               and getattr(walk(doc, "metadata", "namespace"), "value", report["namespace"]) == report["namespace"]]
    if len(targets) != 1:
        raise ValueError("The manifest must contain exactly one matching Deployment.")
    containers = walk(targets[0], "spec", "template", "spec", "containers")
    targets = [container for container in getattr(containers, "value", [])
               if getattr(field(container, "name"), "value", "") == report["container"]]
    if len(targets) != 1:
        raise ValueError("The manifest must contain exactly one matching container.")
    return walk(targets[0], "resources", "requests")


def change_requests(content, report, mode):
    node = requests_node(content, report, mode)
    if not isinstance(node, yaml.MappingNode):
        raise ValueError("Add explicit CPU and memory requests to the tracked YAML.")
    change = []
    for key in ("cpu", "memory"):
        matches = [value for name, value in node.value if name.value == key]
        item = matches[0] if len(matches) == 1 else None
        if not isinstance(item, yaml.ScalarNode):
            raise ValueError(f"Pin an explicit {key} request in the tracked file.")
        original = number(item.value, key)
        metrics = report["resources"][key]
        if not metrics["observed"] or abs(original - metrics["current"]) > 1e-7:
            raise ValueError(f"The Git {key} request differs from the observed Deployment or lacks evidence.")
        after = metrics["proposed"]
        if after == original:
            continue
        if metrics["blocked"] or not isinstance(after, int) or after <= 0:
            raise ValueError(f"The report has no eligible {key} change.")
        replacement = str(after) + ("m" if key == "cpu" else "Mi")
        if item.style in ("'", '"'):
            replacement = item.style + replacement + item.style
        start, end = item.start_mark.index, item.end_mark.index
        raw = content[start:end]
        if raw.strip("'\"") != item.value or re.search(r"&|\*", raw):
            raise ValueError("Use explicit resource values without YAML aliases or tags.")
        # An alias may refer to this scalar elsewhere, even when its source uses a simple value.
        if len(re.findall(r"[&*][\w-]+", content)):
            raise ValueError("Use a resource manifest without YAML anchors or aliases for automated edits.")
        change.append((start, end, replacement))
    if not change:
        raise ValueError("The selected report contains no resource change.")
    for start, end, value in sorted(change, reverse=True):
        content = content[:start] + value + content[end:]
    return content


def proposal(report, argo, repo, manifest, mode, base, submit=False, evidence=None):
    repo = Path(repo).resolve()
    origin = command(["git", "-C", str(repo), "remote", "get-url", "origin"])
    slug = github_repo(origin)
    source = argo["source"]
    if argo["multi_source"] or github_repo(source.get("repoURL", "")) != slug:
        raise ValueError("Select a single-source Argo Application that watches the GitHub repository.")
    if source.get("targetRevision", "HEAD") not in ("HEAD", base, "refs/heads/" + base):
        raise ValueError("The PR must target the branch watched by Argo CD.")
    if not argo["automated"]:
        raise ValueError("Enable automated sync on the Argo Application before using merge-to-deploy.")
    if argo["destination"].get("namespace") != report["namespace"]:
        raise ValueError("The Argo Application destination namespace must match the analyzed workload.")
    destination = argo["destination"]
    if destination.get("server") != "https://kubernetes.default.svc" and destination.get("name") != "in-cluster":
        raise ValueError("Use an Argo Application that deploys into the connected cluster.")
    if {"kind": "Deployment", "name": report["workload"], "namespace": report["namespace"]} not in argo["managed"]:
        raise ValueError("Argo CD does not list this Deployment among the selected application's resources.")
    live_source = PurePosixPath(source.get("path", "."))
    relative = PurePosixPath(manifest)
    if relative.is_absolute() or ".." in relative.parts or not relative.is_relative_to(live_source):
        raise ValueError("Enter a repository-relative YAML path inside the Argo source directory.")
    if mode == "helm":
        values = source.get("helm", {})
        files = values.get("valueFiles", [])
        if not files or relative.relative_to(live_source).as_posix() != files[-1]:
            raise ValueError("Select the last Helm values file listed by the Argo Application.")
        if values.get("parameters") or values.get("fileParameters") or values.get("valuesObject") or values.get("values"):
            raise ValueError("Review inline Helm overrides before using an automated values proposal.")
    elif "helm" in source:
        raise ValueError("Use a tracked values file for a Helm Application.")
    upstream = "https://github.com/" + slug + ".git"
    if source.get("targetRevision", "HEAD") == "HEAD":
        advertised = command(["git", "ls-remote", "--symref", upstream, "HEAD"], timeout=30)
        if f"ref: refs/heads/{base}\tHEAD" not in advertised.splitlines():
            raise ValueError("Argo CD tracks the repository's default branch. Use that branch as the PR base.")
    with tempfile.TemporaryDirectory(prefix="rex-pr-") as directory:
        work = Path(directory) / "checkout"
        command(["git", "clone", "--quiet", "--depth", "1", "--branch", base,
                 upstream, str(work)], timeout=60)
        target = work.joinpath(*relative.parts).resolve()
        if not target.is_relative_to(work.resolve()) or not target.is_file():
            raise ValueError("The selected file does not exist on the Argo-tracked branch.")
        before = target.read_bytes().decode("utf-8")
        after = change_requests(before, report, mode)
        diff = "".join(difflib.unified_diff(before.splitlines(keepends=True), after.splitlines(keepends=True),
                                           fromfile="a/" + manifest, tofile="b/" + manifest))
        if not submit:
            return {"diff": diff}
        if not shutil.which("gh"):
            raise ValueError("Install GitHub CLI and sign in with gh auth login before submitting.")
        command(["gh", "auth", "status", "--hostname", "github.com"])
        branch = "reserve/requests-" + report["workload"][:40] + "-" + uuid.uuid4().hex[:8]
        git = ["git", "-C", str(work)]
        command(git + ["switch", "-c", branch])
        target.write_bytes(after.encode("utf-8"))
        command(git + ["add", "--", relative.as_posix()])
        title = f"Right-size {report['namespace']}/{report['workload']}"
        command(git + ["commit", "-m", title])
        command(git + ["push", "origin", "HEAD:refs/heads/" + branch], timeout=60)
        body = [f"Container: `{report['container']}`. Observation: {report['hours']} hours.",
                "Review the resource diff and use a representative staging load test before merging."]
        for key, value in report["resources"].items():
            body.append(f"- {key}: {value['current']:g} → {value['proposed']:g} ({value['samples']} samples per least-observed replica)")
        if evidence:
            body.append(f"Compared k6 client p95: {evidence['baseline']['latency']:.2f} → {evidence['candidate']['latency']:.2f} ms.")
        body.append(f"Argo CD application `{argo['name']}` tracks `{base}` with automated sync enabled.")
        url = command(["gh", "pr", "create", "--repo", slug, "--base", base, "--head", branch,
                       "--title", title, "--body", "\n".join(body)], timeout=60)
        return {"diff": diff, "url": url}
