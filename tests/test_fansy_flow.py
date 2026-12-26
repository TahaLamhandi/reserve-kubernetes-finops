import unittest

from studio.fansy_flow import check_cadence, check_snapshot


class FansyFlowTests(unittest.TestCase):
    def test_equal_request_counts_do_not_mask_an_interrupted_load_run(self):
        with self.assertRaisesRegex(ValueError, "comparable traffic rates"):
            check_cadence({"requests": 1201, "throughput": 3.8}, {"requests": 1201, "throughput": 10})
        check_cadence({"throughput": 10.01}, {"throughput": 9.99})

    def test_changed_store_requests_invalidate_review(self):
        baseline = {"uid": "store", "image": "fansy:showcase", "requests": {"cpu": "600m"},
                    "limits": {"cpu": "750m"}, "replicas": 1, "ready": 1}
        check_snapshot(baseline, dict(baseline))
        with self.assertRaisesRegex(RuntimeError, "changed"):
            check_snapshot(baseline, {**baseline, "requests": {"cpu": "300m"}})
