import http from 'k6/http';
import { check } from 'k6';

export const options = {
  scenarios: { steady: { executor: 'constant-arrival-rate', rate: Number(__ENV.RATE || 10), timeUnit: '1s', duration: __ENV.DURATION || '2m', preAllocatedVUs: 50, maxVUs: 50 } },
  thresholds: { http_req_failed: ['rate<0.01'], http_req_duration: ['p(95)<500'], dropped_iterations: ['count==0'], checks: ['rate==1'] },
};

export default function () {
  const response = http.get(`${__ENV.BASE_URL || 'http://localhost:8000'}/work?iterations=20000`);
  check(response, { 'work succeeds': (r) => r.status === 200 });
}
