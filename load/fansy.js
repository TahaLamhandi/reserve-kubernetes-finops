import http from 'k6/http';
import {check} from 'k6';
import exec from 'k6/execution';

const base = __ENV.BASE_URL || 'http://localhost:8000';

export const options = {
  scenarios: {
    shopping: {
      executor: 'constant-arrival-rate', rate: Number(__ENV.RATE || 10), timeUnit: '1s',
      duration: __ENV.DURATION || '2m', preAllocatedVUs: 30, maxVUs: 60,
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.01'], http_req_duration: ['p(95)<500'],
    dropped_iterations: ['count==0'], checks: ['rate==1'],
  },
};

export function setup() {
  const response = http.get(base + '/api/store/catalog', {tags: {phase: 'setup'}});
  if (response.status !== 200 || response.json('currency') !== 'MAD') {
    throw new Error('Fansy catalogue could not be loaded.');
  }
  const products = response.json('items').map(item => item.id);
  if (!products.length) throw new Error('Fansy catalogue is empty.');
  return products;
}

export default function (products) {
  const visit = exec.scenario.iterationInTest;
  const product = products[visit % products.length];
  let response;
  if (visit % 10 < 2) {
    response = http.get(base + '/api/store/catalog');
    check(response, {'catalogue returned': r => r.status === 200 && r.json('currency') === 'MAD'});
  } else if (visit % 10 === 2) {
    response = http.post(base + '/api/store/quote', JSON.stringify({lines: [{id: product, quantity: 1}]}),
      {headers: {'Content-Type': 'application/json'}});
    check(response, {'cart priced': r => r.status === 200 && r.json('total') > 0});
  } else {
    response = http.get(base + '/api/store/products/' + encodeURIComponent(product));
    check(response, {'product returned': r => r.status === 200 && r.json('id') === product});
  }
}
