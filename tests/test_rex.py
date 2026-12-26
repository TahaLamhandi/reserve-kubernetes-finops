import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from studio.rex import chart_samples, demand_forecast, deployment_pods, matches_labels, number, sizing
from studio.rex_git import change_requests, github_repo, proposal, select_requests


class RexTests(unittest.TestCase):
    def test_workload_topology_follows_controller_owners(self):
        resources = {
            "replicasets": [{"metadata": {"uid": "replica", "ownerReferences": [{"uid": "target", "controller": True}]}}],
            "pods": [
                {"metadata": {"uid": "mine", "ownerReferences": [{"uid": "replica", "controller": True}]},
                 "status": {"phase": "Running"}},
                {"metadata": {"uid": "unrelated", "ownerReferences": [{"uid": "other", "controller": True}]}},
                {"metadata": {"uid": "starting", "ownerReferences": [{"uid": "replica", "controller": True}]},
                 "status": {"phase": "Pending"}},
            ],
        }
        kube = lambda _, kind: {"items": resources[kind]}
        deployment = {"metadata": {"uid": "target"}}
        self.assertEqual([pod["metadata"]["uid"] for pod in deployment_pods(kube, deployment)], ["mine", "starting"])
        self.assertEqual([pod["metadata"]["uid"] for pod in deployment_pods(kube, deployment, True)], ["mine"])

    def test_chart_does_not_treat_missing_replica_as_zero_usage(self):
        self.assertEqual(chart_samples({"a": [(1, 10), (2, 20)], "b": [(1, 30)]}, ["a", "b"]), [[1, 20]])

    def test_pdb_uses_deployment_label_expressions(self):
        selector = {"matchLabels": {"team": "shop"}, "matchExpressions": [{"key": "app", "operator": "In", "values": ["checkout"]}]}
        self.assertTrue(matches_labels(selector, {"team": "shop", "app": "checkout"}))
        self.assertFalse(matches_labels(selector, {"team": "shop", "app": "search"}))
        self.assertFalse(matches_labels(None, {}))

    def test_per_replica_coverage_and_worst_replica(self):
        hot = [(t, 260) for t in range(0, 601, 15)]
        cool = [(t, 35) for t in range(0, 601, 15)]
        full = sizing({"a": hot, "b": cool}, ["a", "b"], 600, "cpu", 15, 0, 600)
        self.assertEqual(full["proposed"], 338)
        missing = sizing({"a": hot}, ["a", "b"], 600, "cpu", 15, 0, 600)
        self.assertFalse(missing["observed"])
        self.assertEqual(missing["proposed"], 600)
        sparse = sizing({"a": hot[:10] + hot[-10:]}, ["a"], 600, "cpu", 15, 0, 600)
        self.assertFalse(sparse["observed"])
        self.assertLess(sparse["coverage"], 70)

    def test_accepts_decimal_and_binary_kubernetes_quantities(self):
        self.assertEqual(number("1Gi", "memory"), 1024)
        self.assertEqual(number("5e-1", "cpu"), 500)

    def test_forecast_requires_hours_of_reliable_growth(self):
        trend = [(hour * 3600 + offset, 100 + 20 * hour)
                 for hour in range(10) for offset in range(60, 3500, 300)]
        self.assertAlmostEqual(demand_forecast(trend, 36000), 300)
        self.assertIsNone(demand_forecast([(t, 200) for t, _ in trend], 36000))
        self.assertIsNone(demand_forecast(trend[-24:], 36000))

    def test_git_change_preserves_comments_and_checks_baseline(self):
        text = (
            "apiVersion: apps/v1\nkind: Deployment\nmetadata: {name: orders}\n"
            "spec:\n  template:\n    spec:\n      containers:\n"
            "      - name: api\n        resources:\n          requests:\n"
            "            cpu: '500m' # current\n            memory: 512Mi\n"
        )
        report = {"namespace": "demo", "workload": "orders", "container": "api", "resources": {
            "cpu": {"current": 500, "proposed": 250, "observed": True, "blocked": False},
            "memory": {"current": 512, "proposed": 512, "observed": True, "blocked": False},
        }}
        self.assertEqual(change_requests(text, report, "manifest"), text.replace("'500m'", "'250m'"))
        select_requests(report, cpu="300m")
        self.assertEqual(change_requests(text, report, "manifest"), text.replace("'500m'", "'300m'"))
        with self.assertRaisesRegex(ValueError, "between"):
            select_requests(report, cpu="200m")
        with self.assertRaisesRegex(ValueError, "differs"):
            change_requests(text.replace("500m", "300m"), report, "manifest")

    def test_rejects_non_github_sources(self):
        self.assertEqual(github_repo("git@github.com:Example/Orders.git"), "example/orders")
        with self.assertRaises(ValueError):
            github_repo("https://git.internal/example/orders")

    def test_pull_request_preview_and_submit_are_distinct(self):
        args_seen = []
        def run(args, **kwargs):
            args_seen.append(args)
            if "get-url" in args:
                return "https://github.com/example/orders.git"
            if "clone" in args:
                checkout = Path(args[-1])
                (checkout / "chart").mkdir(parents=True)
                (checkout / "chart/resources.yaml").write_text(
                    "resources:\n  requests: {cpu: 500m, memory: 512Mi}\n", encoding="utf-8"
                )
            if args[:3] == ["gh", "pr", "create"]:
                return "https://github.com/example/orders/pull/1"
            return ""

        report = {"namespace": "demo", "workload": "orders", "container": "api", "hours": 24, "resources": {
            "cpu": {"current": 500, "proposed": 250, "observed": True, "blocked": False, "samples": 50},
            "memory": {"current": 512, "proposed": 512, "observed": True, "blocked": False, "samples": 50},
        }}
        argo = {
            "name": "orders", "automated": True, "multi_source": False,
            "source": {"repoURL": "git@github.com:example/orders.git", "targetRevision": "main",
                       "path": "chart", "helm": {"valueFiles": ["resources.yaml"]}},
            "destination": {"namespace": "demo", "server": "https://kubernetes.default.svc"},
            "managed": [{"kind": "Deployment", "name": "orders", "namespace": "demo"}],
        }
        with tempfile.TemporaryDirectory() as directory, patch("studio.rex_git.command", side_effect=run), patch("studio.rex_git.shutil.which", return_value="gh"):
            preview = proposal(report, argo, directory, "chart/resources.yaml", "helm", "main")
            self.assertIn("cpu: 250m", preview["diff"])
            self.assertFalse(any("push" in args or args[0] == "gh" for args in args_seen))
            submitted = proposal(report, argo, directory, "chart/resources.yaml", "helm", "main", submit=True)
            self.assertEqual(submitted["url"], "https://github.com/example/orders/pull/1")
            self.assertTrue(any("push" in args for args in args_seen))
