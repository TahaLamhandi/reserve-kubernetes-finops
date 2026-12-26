import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


def load_script(name):
    path = Path(__file__).resolve().parents[1] / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


collector = load_script("collect-observations")
comparison = load_script("compare-load")


class CollectorTests(unittest.TestCase):
    def test_quantities_preserve_vpa_floors(self):
        for value, resource, expected in (("0.25", "cpu", 250), ("250m", "cpu", 250),
                                          ("1Gi", "memory", 1024), ("262144001", "memory", 251)):
            with self.subTest(value=value):
                self.assertEqual(collector.quantity(value, resource), expected)

    def test_invalid_units_fail(self):
        with self.assertRaises(ValueError):
            collector.quantity("250bananas", "memory")

    def test_replicas_are_not_summed_for_per_pod_requests(self):
        series = [{"values": [[1, "10"], [2, "15"]]}, {"values": [[1, "20"]]}]
        self.assertEqual(collector.max_series(series), {1: 20, 2: 15})

    def test_invalid_samples_fail(self):
        with self.assertRaises(RuntimeError):
            collector.max_series([{"values": [[1, "NaN"]]}])


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.baseline = dict(latency=100, errors=0, requests=1200, dropped=0)
        self.resources = [250, 256, 150, 128]

    def test_safe_reduction_passes(self):
        comparison.compare(self.baseline, dict(self.baseline, latency=109), self.resources)

    def test_unsafe_measurements_fail(self):
        for changes in ({"latency": 111}, {"errors": 0.01}, {"dropped": 1}, {"requests": 1000}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                comparison.compare(self.baseline, dict(self.baseline, **changes), self.resources)

    def test_bad_baseline_fails(self):
        with self.assertRaises(ValueError):
            comparison.compare(dict(self.baseline, errors=0.1), self.baseline, self.resources)

    def test_resource_increase_fails(self):
        with self.assertRaises(ValueError):
            comparison.compare(self.baseline, self.baseline, [250, 256, 300, 128])

    def test_immaterial_reduction_fails(self):
        with self.assertRaises(ValueError):
            comparison.compare(self.baseline, self.baseline, [250, 256, 250, 250])

    def test_nonfinite_report_fails(self):
        report = {"metrics": {"http_req_duration": {"p(95)": float("nan")},
                              "http_req_failed": {"value": 0}, "http_reqs": {"count": 1200}}}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "summary.json"
            path.write_text(json.dumps(report), encoding="utf-8")
            with self.assertRaises(ValueError):
                comparison.metrics(path)
