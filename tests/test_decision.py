import sys
import unittest
from pathlib import Path
from datetime import datetime, timedelta, timezone

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "demo-api"))
from app.decision import RecommendationInput, recommend
from pydantic import ValidationError


def data(**changes):
    now = datetime.now(timezone.utc)
    values = dict(workload="demo-app", samples=[{"observed_at": now - timedelta(seconds=20 * i), "cpu_millicores": 100, "memory_mib": 100} for i in range(20)],
                  observed_requests=1200, representative=True,
                  current_cpu_millicores=250, current_memory_mib=256, p95_latency_ms=100,
                  latency_slo_ms=500, error_rate=0, error_rate_slo=0.01,
                  cpu_price_per_core_hour=0.03, memory_price_per_gib_hour=0.004)
    values.update(changes)
    for i, sample in enumerate(values["samples"]):
        if "observed_at" not in sample:
            values["samples"][i] = {**sample, "observed_at": now - timedelta(seconds=20 * i)}
    return RecommendationInput(**values)


class DecisionTests(unittest.TestCase):
    def test_reduction_keeps_headroom(self):
        result = recommend(data())
        self.assertTrue(result["approved_for_test"])
        self.assertEqual(result["candidate"], {"cpu_millicores": 130, "memory_mib": 128})
        self.assertGreater(result["estimated_hourly_savings"], 0)

    def test_sparse_samples_are_rejected(self):
        self.assertFalse(recommend(data(samples=[{"cpu_millicores": 100, "memory_mib": 100}]))["approved_for_test"])

    def test_slo_violation_is_rejected(self):
        self.assertFalse(recommend(data(p95_latency_ms=600))["approved_for_test"])

    def test_vpa_above_current_requests_rejects_reduction(self):
        result = recommend(data(vpa_cpu_millicores=300, vpa_memory_mib=200))
        self.assertFalse(result["approved_for_test"])

    def test_vpa_minimum_is_preserved(self):
        result = recommend(data(vpa_cpu_millicores=200, vpa_memory_mib=200))
        self.assertEqual(result["candidate"], {"cpu_millicores": 200, "memory_mib": 200})

    def test_usage_headroom_above_current_rejects_reduction(self):
        samples = [{"cpu_millicores": 240, "memory_mib": 100}] * 20
        self.assertFalse(recommend(data(samples=samples))["approved_for_test"])

    def test_nonfinite_measurements_are_invalid(self):
        for value in (float('nan'), float('inf')):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                data(samples=[{"cpu_millicores": value, "memory_mib": 100}] * 20)

    def test_slo_boundaries_are_rejected(self):
        for changes in ({"p95_latency_ms": 500}, {"error_rate": 0.01}):
            with self.subTest(changes=changes):
                self.assertFalse(recommend(data(**changes))["approved_for_test"])

    def test_tiny_savings_are_rejected(self):
        result = recommend(data(vpa_cpu_millicores=250, vpa_memory_mib=250))
        self.assertFalse(result["approved_for_test"])

    def test_stale_samples_are_rejected(self):
        value = data()
        for sample in value.samples:
            sample.observed_at -= timedelta(hours=1)
        self.assertFalse(recommend(value)["approved_for_test"])

    def test_duplicate_timestamps_are_rejected(self):
        value = data()
        value.samples[1].observed_at = value.samples[0].observed_at
        self.assertFalse(recommend(value)["approved_for_test"])

    def test_spike_is_protected_even_above_p95(self):
        value = data()
        value.samples[0].cpu_millicores = 400
        self.assertFalse(recommend(value)["approved_for_test"])

    def test_short_window_is_rejected(self):
        value = data()
        for i, sample in enumerate(value.samples):
            sample.observed_at = datetime.now(timezone.utc) - timedelta(seconds=i)
        self.assertFalse(recommend(value)["approved_for_test"])

    def test_traffic_confirmation_is_required(self):
        self.assertFalse(recommend(data(representative=False))["approved_for_test"])
        self.assertFalse(recommend(data(observed_requests=10))["approved_for_test"])


if __name__ == "__main__":
    unittest.main()
