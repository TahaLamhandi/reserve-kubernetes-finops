import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps/demo-api"))
from fastapi.testclient import TestClient
from app.main import app
from test_decision import data


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.environment = patch.dict(os.environ, {
            "FINOPS_DB_PATH": str(Path(self.directory.name) / "finops.db"),
            "FINOPS_VIEWER_TOKEN": "viewer-test-token",
            "FINOPS_REVIEWER_TOKEN": "reviewer-test-token",
        })
        self.environment.start()
        self.client = TestClient(app)
        self.viewer = {"Authorization": "Bearer viewer-test-token"}
        self.reviewer = {"Authorization": "Bearer reviewer-test-token"}

    def tearDown(self):
        self.client.close()
        self.environment.stop()
        self.directory.cleanup()

    def proposal(self):
        response = self.client.post('/recommend', json=data().model_dump(mode='json'), headers=self.viewer)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()['id']

    def evidence(self):
        return {"created_at": datetime.now(timezone.utc).isoformat(), "resources": [250, 256, 130, 128],
                "baseline": dict(latency=100, errors=0, requests=1200, dropped=0),
                "candidate": dict(latency=105, errors=0, requests=1200, dropped=0)}

    def test_health_work_and_metrics(self):
        self.assertEqual(self.client.get('/healthz').json(), {"status": "ok"})
        self.assertEqual(self.client.get('/work?iterations=500001').status_code, 422)
        self.assertIn('demo_http_requests_total', self.client.get('/metrics').text)
        self.assertIn('Fansy', self.client.get('/').text)
        self.assertIn('FinOps Control Room', self.client.get('/control-room').text)

    def test_fansy_cart_uses_catalogue_prices(self):
        catalogue = self.client.get('/api/store/catalog').json()
        self.assertEqual(catalogue['currency'], 'MAD')
        product = catalogue['items'][0]
        self.assertEqual(self.client.get('/api/store/products/' + product['id']).json()['id'], product['id'])
        result = self.client.post('/api/store/quote', json={'lines': [{'id': product['id'], 'quantity': 2, 'price': 1}]})
        self.assertEqual(result.json()['total'], 2 * product['price'])
        self.assertEqual(self.client.post('/api/store/quote', json={'lines': [{'id': 'missing', 'quantity': 1}]}).status_code, 422)

    def test_missing_credentials_cannot_read_records(self):
        self.assertEqual(self.client.get('/api/recommendations').status_code, 401)
        self.assertEqual(self.client.get('/api/recommendations', headers={"Authorization": "Basic viewer-test-token"}).status_code, 401)

    def test_review_disabled_without_configuration(self):
        identity = self.proposal()
        with patch.dict(os.environ, {"FINOPS_REVIEWER_TOKEN": ""}):
            response = self.client.post(f'/api/recommendations/{identity}/approve', headers=self.reviewer)
            self.assertEqual(response.status_code, 503)

    def test_history_survives_client_restart(self):
        identity = self.proposal()
        with TestClient(app) as another:
            self.assertEqual(another.get(f'/api/recommendations/{identity}', headers=self.viewer).status_code, 200)

    def test_viewer_cannot_approve(self):
        identity = self.proposal()
        response = self.client.post(f'/api/recommendations/{identity}/approve', headers=self.viewer)
        self.assertEqual(response.status_code, 403)

    def test_approval_requires_validation(self):
        identity = self.proposal()
        response = self.client.post(f'/api/recommendations/{identity}/approve', headers=self.reviewer)
        self.assertEqual(response.status_code, 409)

    def test_full_review_persists_audit_history(self):
        identity = self.proposal()
        response = self.client.post(f'/api/recommendations/{identity}/validation', json=self.evidence(), headers=self.reviewer)
        self.assertEqual(response.status_code, 200, response.text)
        response = self.client.post(f'/api/recommendations/{identity}/approve', headers=self.reviewer)
        self.assertEqual(response.status_code, 200, response.text)
        record = self.client.get(f'/api/recommendations/{identity}', headers=self.viewer).json()
        self.assertEqual(record['status'], 'approved')
        self.assertEqual([item['action'] for item in record['events']], ['created', 'validated', 'approved'])
        self.assertEqual(self.client.post(f'/api/recommendations/{identity}/reject', headers=self.reviewer).status_code, 409)

    def test_invalid_or_mismatched_evidence_is_rejected(self):
        identity = self.proposal()
        for changes in ({"resources": [250, 256, 125, 128]}, {"candidate": dict(latency=600, errors=0, requests=1200, dropped=0)}):
            report = {**self.evidence(), **changes}
            with self.subTest(changes=changes):
                self.assertEqual(self.client.post(f'/api/recommendations/{identity}/validation', json=report, headers=self.reviewer).status_code, 422)

    def test_blocked_recommendation_cannot_be_approved(self):
        response = self.client.post('/recommend', json=data(representative=False).model_dump(mode='json'), headers=self.viewer)
        identity = response.json()['id']
        self.assertEqual(self.client.post(f'/api/recommendations/{identity}/approve', headers=self.reviewer).status_code, 409)

    def test_telemetry_and_run_access(self):
        self.assertEqual(self.client.get('/api/overview').status_code, 401)
        self.assertEqual(self.client.get('/api/runs').status_code, 401)
        self.assertEqual(self.client.get('/api/runs', headers=self.viewer).json(), [])

    def test_only_approved_verified_deployment_can_be_recorded(self):
        identity = self.proposal()
        report = {**self.evidence(), 'passed': True, 'workload': 'demo/demo-app',
                  'verification': dict(latency=100, errors=0, requests=301, dropped=0),
                  'delivery': {'mode': 'local_argo', 'revision': 'test-revision'}}
        route = f'/api/recommendations/{identity}/deployment'
        self.assertEqual(self.client.post(route, json=report, headers=self.reviewer).status_code, 409)
        self.client.post(f'/api/recommendations/{identity}/validation', json=self.evidence(), headers=self.reviewer)
        self.client.post(f'/api/recommendations/{identity}/approve', headers=self.reviewer)
        self.assertEqual(self.client.post(route, json=report, headers=self.viewer).status_code, 403)
        bad = {**report, 'verification': dict(latency=800, errors=0, requests=301, dropped=0)}
        self.assertEqual(self.client.post(route, json=bad, headers=self.reviewer).status_code, 422)
        self.assertEqual(self.client.post(route, json=report, headers=self.reviewer).status_code, 200)
        self.assertEqual(len(self.client.get('/api/runs', headers=self.viewer).json()), 1)
