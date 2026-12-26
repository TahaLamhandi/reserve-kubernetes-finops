import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from studio.delivery import publish


def git(arguments):
    return subprocess.check_output([str(arg) for arg in arguments], text=True, stderr=subprocess.PIPE).strip()


class StudioDeliveryTests(unittest.TestCase):
    def test_reviewed_revisions_preserve_tested_chart_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            source.mkdir()
            git(["git", "init", "-b", "main", source])
            chart = source / "charts/demo-app"
            chart.mkdir(parents=True)
            defaults = chart / "values.yaml"
            defaults.write_text("persistence: {enabled: true}\n")
            (chart / "templates").mkdir()
            (chart / "templates/dashboard.yaml").write_text("legacy dashboard\n")
            git(["git", "-C", source, "add", "."])
            git(["git", "-C", source, "-c", "user.name=Test", "-c", "user.email=test@localhost",
                 "commit", "-m", "witness defaults"])
            repo = root / ".local/gitops/repositories/finops.git"
            repo.parent.mkdir(parents=True)
            git(["git", "clone", "--bare", source, repo])
            folder = root / "experiment"
            folder.mkdir()
            (folder / "chart-defaults.yaml").write_text("persistence: {enabled: false}\n")
            for stage, request in (("baseline", "500m"), ("candidate", "250m")):
                (folder / (stage + ".yaml")).write_text("resources: {requests: {cpu: " + request + "}}\n")
            revisions = publish(folder, root, git)
            self.assertEqual(publish(folder, root, git), revisions)
            self.assertEqual(json.loads((folder / "revisions.json").read_text()), revisions)
            for stage, revision in zip(("baseline", "candidate"), revisions):
                actual = git(["git", "-C", repo, "show", revision + ":charts/demo-app/values.yaml"])
                self.assertEqual(actual, "persistence: {enabled: false}")
                values = git(["git", "-C", repo, "show", revision + ":charts/demo-app/studio.yaml"])
                self.assertEqual(values, (folder / (stage + ".yaml")).read_text().strip())
            fansy = root / "fansy-experiment"
            fansy.mkdir()
            for filename in ("chart-defaults.yaml", "baseline.yaml", "candidate.yaml"):
                (fansy / filename).write_bytes((folder / filename).read_bytes())
            (fansy / "dashboard.yaml").write_text("Fansy storefront dashboard\n")
            for revision in publish(fansy, root, git, "fansy"):
                dashboard = git(["git", "-C", repo, "show", revision + ":charts/demo-app/templates/dashboard.yaml"])
                self.assertEqual(dashboard, "Fansy storefront dashboard")
