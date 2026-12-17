// Cutover under load. Readers hit the gateway at a fixed rate while scripts/cutover.sh moves the
// "catalog-read" flag 0 -> 10 -> 50 -> 100 -> 0 (rollback) -> 100. A writer updates prices through the
// monolith's admin API and measures how long the new service takes to show each change (CDC freshness).
import http from 'k6/http';
import { check, sleep } from 'k6';
import { Counter, Trend } from 'k6/metrics';

const GW = __ENV.GATEWAY || 'http://127.0.0.1:8000';
const MONO = __ENV.MONOLITH || 'http://127.0.0.1:5200';
const NEW = __ENV.CATALOG || 'http://127.0.0.1:8081';
const RATE = Number(__ENV.RATE || 150);
const DURATION = __ENV.DURATION || '6m';

const byTarget = { monolith: new Trend('latency_monolith', true), catalog: new Trend('latency_catalog', true) };
const served = new Counter('served');
const freshness = new Trend('cdc_freshness_ms', true);
const stale = new Counter('cdc_not_visible_10s');

export const options = {
  discardResponseBodies: false,
  scenarios: {
    readers: { executor: 'constant-arrival-rate', rate: RATE, timeUnit: '1s', duration: DURATION, preAllocatedVUs: 60, maxVUs: 300, exec: 'read' },
    writer: { executor: 'constant-vus', vus: 1, duration: DURATION, exec: 'write' },
  },
  thresholds: {
    'http_req_failed{kind:read}': ['rate==0'],
    checks: ['rate==1'],
  },
};

export function setup() {
  const r = http.post(`${MONO}/api/authenticate`, JSON.stringify({ username: __ENV.ESHOP_ADMIN_USER, password: __ENV.ESHOP_ADMIN_PASSWORD }),
    { headers: { 'Content-Type': 'application/json' } });
  return { token: r.json('token') };
}

function pick() {
  const n = Math.random();
  if (n < 0.6) {
    const size = [10, 20, 50][Math.floor(Math.random() * 3)];
    let q = `pageSize=${size}&pageIndex=${Math.floor(Math.random() * 40)}`;
    if (Math.random() < 0.5) q += `&catalogBrandId=${1 + Math.floor(Math.random() * 5)}`;
    if (Math.random() < 0.3) q += `&catalogTypeId=${1 + Math.floor(Math.random() * 4)}`;
    return `/api/catalog-items?${q}`;
  }
  if (n < 0.9) return `/api/catalog-items/${1 + Math.floor(Math.random() * 12)}`; // the original items, stable ids
  return Math.random() < 0.5 ? '/api/catalog-brands' : '/api/catalog-types';
}

export function read() {
  const r = http.get(GW + pick(), { tags: { kind: 'read' } });
  const target = r.headers['X-Served-By'] || 'unknown';
  served.add(1, { target });
  if (byTarget[target]) byTarget[target].add(r.timings.duration);
  check(r, { 'status 200': (x) => x.status === 200, 'json body': (x) => x.status !== 200 || x.body.startsWith('{') });
}

export function write(data) {
  const id = 1 + Math.floor(Math.random() * 12);
  const cur = http.get(`${MONO}/api/catalog-items/${id}`, { tags: { kind: 'write-read' } }).json('catalogItem');
  const price = Number((5 + Math.random() * 90).toFixed(2));
  const body = { id, catalogBrandId: cur.catalogBrandId, catalogTypeId: cur.catalogTypeId, description: cur.description,
    name: cur.name, pictureUri: cur.pictureUri, price };
  const t0 = Date.now();
  const u = http.put(`${MONO}/api/catalog-items`, JSON.stringify(body),
    { headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${data.token}` }, tags: { kind: 'write' } });
  check(u, { 'update 200': (x) => x.status === 200 });
  while (Date.now() - t0 < 10000) {
    const r = http.get(`${NEW}/api/catalog-items/${id}`, { tags: { kind: 'freshness' } });
    if (r.status === 200 && Number(r.json('catalogItem.price')) === price) {
      freshness.add(Date.now() - t0);
      sleep(1);
      return;
    }
    sleep(0.05);
  }
  stale.add(1);
}
