// tests/load/saturation.js — throughput limit of the host search. Manual run, not in CI.
//
// Closed model: 20 users send the next search as soon as the previous answer
// comes back. The rate reached is the limit of this machine; compare it with the
// 10 per second NFR-01 asks for to see the margin.
//
//   k6 run -e BASE_URL=http://localhost:8080 tests/load/saturation.js
import http from 'k6/http';
import { check } from 'k6';

export const options = { vus: 20, duration: '30s' };

const BASE_URL = __ENV.BASE_URL || 'http://localhost:8080';
const DISTRICT = encodeURIComponent('Центральный');

function day(offset) {
  return new Date(Date.now() + offset * 86400000).toISOString().slice(0, 10);
}

export default function () {
  const start = 1 + Math.floor(Math.random() * 21);
  const nights = 1 + Math.floor(Math.random() * 7);
  const response = http.get(
    `${BASE_URL}/v1/hosts?district=${DISTRICT}&check_in=${day(start)}&check_out=${day(start + nights)}`,
    { tags: { name: 'searchHosts' } },
  );
  check(response, { 'status is 200': (r) => r.status === 200 });
}
