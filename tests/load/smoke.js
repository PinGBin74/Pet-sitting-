// tests/load/smoke.js — smoke check of NFR-01 at the rate the requirement names.
//
// NFR-01: 95 % of host searches by district and dates within 300 ms, no errors,
// at 10 searches per second, with 100 approved hosts and 2 000 bookings
// (load them first: tests/load/data.sql).
//
//   k6 run -e BASE_URL=http://localhost:8080 tests/load/smoke.js
import http from 'k6/http';
import { check } from 'k6';

export const options = {
  scenarios: {
    nfr01: {
      // Open model: a fixed request rate, whatever the response time.
      // 10 users without pauses would send as fast as the service answers —
      // a throughput test, not the condition NFR-01 states.
      executor: 'constant-arrival-rate',
      rate: 10, // NFR-01: 10 searches per second
      timeUnit: '1s',
      duration: '30s',
      preAllocatedVUs: 10,
      maxVUs: 50, // enough to keep the rate if responses slow down
    },
  },
  thresholds: {
    'http_req_duration{expected_response:true}': ['p(95)<300'], // NFR-01: p95 ≤ 300 ms
    http_req_failed: ['rate==0'], // NFR-01: no errors
    dropped_iterations: ['count==0'], // the rate was really reached, else the check proves nothing
    checks: ['rate==1'],
  },
};

const BASE_URL = __ENV.BASE_URL || 'http://localhost:8080';
const DISTRICT = encodeURIComponent('Центральный');

// Relative to today, not fixed: the check must not depend on when it runs.
function day(offset) {
  return new Date(Date.now() + offset * 86400000).toISOString().slice(0, 10);
}

export default function () {
  // Stays of 1–7 nights starting within the next three weeks, so some hosts are full.
  const start = 1 + Math.floor(Math.random() * 21);
  const nights = 1 + Math.floor(Math.random() * 7);
  const response = http.get(
    `${BASE_URL}/v1/hosts?district=${DISTRICT}&check_in=${day(start)}&check_out=${day(start + nights)}`,
    { tags: { name: 'searchHosts' } },
  );
  check(response, {
    'status is 200': (r) => r.status === 200,
    'hosts are listed': (r) => r.json('items').length > 0,
  });
}
