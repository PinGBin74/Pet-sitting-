// @vitest-environment node
//
// Consumer expectations (docs/api/consumer-expectations.md) checked against a
// running provider: the API behind nginx, as the client sees it. Each test
// checks the schema of the answer and, by name, the fields the screens read:
// renaming one of them fails here before it fails in front of a user.
//
//   docker compose up -d && npm run test:contract
//   API_URL=http://localhost:8080 npm run test:contract   (the API itself)
import { beforeAll, describe, expect, it } from 'vitest';
import { validateResponse } from '@/api/validate.js';

const API = process.env.API_URL ?? 'http://localhost:3001/api';
const HOST_ID = 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbb1'; // seeds/02_hosts.sql
const DISTRICT = 'Центральный';
const PROBLEM = 'https://petsitting.example/problems/';

const run = Date.now().toString(36);
const email = `contract-${run}@example.com`;
const password = `contract-${run}-password`;
let token;
let cookie;

// Far ahead and different on every run, so earlier runs never fill the host
const day = (offset) => {
    const d = new Date();
    d.setDate(d.getDate() + offset);
    return d.toISOString().slice(0, 10);
};
const start = 200 + (Date.now() % 500);
const stay = { check_in: day(start), check_out: day(start + 3) };

async function call(path, { method = 'GET', body, headers = {} } = {}) {
    const response = await fetch(API + path, {
        method,
        headers: {
            Accept: 'application/json',
            ...(body ? { 'Content-Type': 'application/json' } : {}),
            ...(token ? { Authorization: `Bearer ${token}` } : {}),
            ...headers,
        },
        body: body ? JSON.stringify(body) : undefined,
    });
    const text = await response.text();
    return {
        status: response.status,
        headers: response.headers,
        body: text ? JSON.parse(text) : null,
    };
}

beforeAll(async () => {
    const created = await call('/v1/users', {
        method: 'POST',
        body: { email, password, display_name: 'Контракт' },
    });
    expect(created.status).toBe(201);
    validateResponse('registerUser', created.body);

    const issued = await call('/v1/auth/token', { method: 'POST', body: { email, password } });
    expect(issued.status).toBe(200);
    validateResponse('issueToken', issued.body);
    token = issued.body.access_token;
    cookie = issued.headers.get('set-cookie');
});

describe('consumer expectations', () => {
    it('sign-in sets the refresh cookie where the page can send it, HttpOnly', () => {
        expect(cookie).toMatch(/^refresh_token=/);
        expect(cookie).toMatch(/HttpOnly/i);
        expect(cookie).toMatch(/SameSite=Strict/i);
        // Behind nginx the page sees the API under /api
        if (API.endsWith('/api')) expect(cookie).toMatch(/Path=\/api\/v1\/auth/);
    });

    it('refresh with the cookie gives a new token and a new cookie', async () => {
        const value = cookie.split(';')[0];
        const refreshed = await call('/v1/auth/refresh', {
            method: 'POST',
            headers: { Cookie: value },
        });
        expect(refreshed.status).toBe(200);
        validateResponse('refreshToken', refreshed.body);
        expect(refreshed.headers.get('set-cookie').split(';')[0]).not.toBe(value);
        token = refreshed.body.access_token;
    });

    it('wrong password: a problem the client tells apart by type, with a request id', async () => {
        const saved = token;
        token = undefined;
        const refused = await call('/v1/auth/token', {
            method: 'POST',
            body: { email, password: 'wrong-password' },
        });
        token = saved;
        expect(refused.status).toBe(401);
        validateResponse('Problem', refused.body);
        expect(refused.body.type).toBe(`${PROBLEM}invalid-credentials`);
        expect(refused.body.request_id).toBeTruthy();
    });

    it('search: the fields a notice is drawn from', async () => {
        const query = new URLSearchParams({ district: DISTRICT, ...stay });
        const page = await call(`/v1/hosts?${query}`);
        expect(page.status).toBe(200);
        validateResponse('searchHosts', page.body);
        const host = page.body.items.find((h) => h.id === HOST_ID);
        expect(host).toBeDefined();
        for (const field of [
            'display_name',
            'price_per_night',
            'capacity',
            'free_places',
            'reviews_count',
        ]) {
            expect(host, field).toHaveProperty(field);
        }
        expect(host).toHaveProperty('rating');
        expect(host.free_places).toBeLessThanOrEqual(host.capacity);
    });

    it('host page: the public profile by id, open without signing in', async () => {
        const saved = token;
        token = undefined;
        const host = await call(`/v1/hosts/${HOST_ID}`);
        token = saved;
        expect(host.status).toBe(200);
        validateResponse('getHost', host.body);
        expect(host.body.display_name).toBeTruthy();
    });

    let petId;
    it('pet card: created and listed', async () => {
        const created = await call('/v1/pets', {
            method: 'POST',
            body: { species: 'dog', breed: 'Корги', weight_kg: 11.5, vaccinated_on: day(-30) },
        });
        expect(created.status).toBe(201);
        validateResponse('createPet', created.body);
        petId = created.body.id;
        const list = await call('/v1/pets?limit=100');
        validateResponse('listPets', list.body);
        expect(list.body.items.map((p) => p.id)).toContain(petId);
    });

    let bookingId;
    it('request: the answer carries the host, a repeat with the same key is the same booking', async () => {
        const body = { host_id: HOST_ID, pet_id: petId, ...stay };
        const key = { 'Idempotency-Key': `contract-${run}` };
        const first = await call('/v1/bookings', { method: 'POST', body, headers: key });
        expect(first.status).toBe(201);
        validateResponse('createBooking', first.body);
        expect(first.body.status).toBe('requested');
        expect(first.body.host).toMatchObject({ district: DISTRICT });
        expect(first.body.host.display_name).toBeTruthy();
        expect(first.body.expires_at).toBeTruthy();
        bookingId = first.body.id;

        const repeat = await call('/v1/bookings', { method: 'POST', body, headers: key });
        expect(repeat.status).toBe(200);
        expect(repeat.body.id).toBe(bookingId);
    });

    it('my bookings: the list shows whom the pet stays with', async () => {
        const list = await call('/v1/bookings?as=owner&limit=100');
        expect(list.status).toBe(200);
        validateResponse('listBookings', list.body);
        const mine = list.body.items.find((b) => b.id === bookingId);
        expect(mine.host.price_per_night).toBeGreaterThan(0);
        expect(mine.pet.breed).toBe('Корги');
    });

    it('cancellation: cancelled, and a second one changes nothing', async () => {
        const first = await call(`/v1/bookings/${bookingId}/cancellation`, {
            method: 'POST',
            body: {},
        });
        expect(first.status).toBe(201);
        validateResponse('cancelBooking', first.body);
        expect(first.body.status).toBe('cancelled');
        const again = await call(`/v1/bookings/${bookingId}/cancellation`, {
            method: 'POST',
            body: {},
        });
        expect(again.status).toBe(200);
    });
});
