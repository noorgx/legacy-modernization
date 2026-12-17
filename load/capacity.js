// Before/after at a fixed rate: the same catalog reads served by the monolith or the new service.
// TARGET=monolith|catalog (gateway with X-Route-To), or BASE=<url> to hit a backend directly.
import http from 'k6/http';
import { check } from 'k6';

const BASE = __ENV.BASE || 'http://gateway:8080';
const headers = __ENV.TARGET ? { 'X-Route-To': __ENV.TARGET } : {};

export const options = {
  scenarios: { load: { executor: 'constant-arrival-rate', rate: Number(__ENV.RATE || 500), timeUnit: '1s', duration: __ENV.DURATION || '40s', preAllocatedVUs: 100, maxVUs: 600 } },
  summaryTrendStats: ['med', 'p(95)', 'p(99)', 'max'],
};

export default function () {
  const path = Math.random() < 0.7
    ? `/api/catalog-items?pageSize=20&pageIndex=${Math.floor(Math.random() * 100)}&catalogBrandId=${1 + Math.floor(Math.random() * 5)}`
    : `/api/catalog-items/${1 + Math.floor(Math.random() * 20000)}`;
  const r = http.get(BASE + path, { headers });
  check(r, { ok: (x) => x.status === 200 || x.status === 404 });
}
