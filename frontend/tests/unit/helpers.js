import { mount, flushPromises } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import { createMemoryHistory } from 'vue-router';
import { createAppRouter } from '@/router/index.js';

export const HOST = {
    id: 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbb1',
    district: 'Центральный',
    price_per_night: 1000,
    capacity: 3,
    about: 'Квартира, свой кот спокойный.',
    photo_ids: [],
    rating: 4.8,
    reviews_count: 12,
};

export const PET = {
    id: 'cccccccc-cccc-cccc-cccc-ccccccccccc1',
    species: 'dog',
    breed: 'Корги',
    weight_kg: 11.5,
    vaccinated_on: '2026-11-03',
    notes: '',
};

export function booking(overrides = {}) {
    return {
        id: '3fa85f64-5717-4562-b3fc-2c963f66afa6',
        host_id: HOST.id,
        owner_id: '00000000-0000-0000-0000-0000000000a1',
        pet: {
            pet_id: PET.id,
            species: 'dog',
            breed: 'Корги',
            weight_kg: 11.5,
            vaccinated_on: '2026-11-03',
        },
        check_in: '2099-12-20',
        check_out: '2099-12-27',
        status: 'requested',
        requested_at: '2099-12-04T09:00:00Z',
        expires_at: '2099-12-06T09:00:00Z',
        counterpart_contact: null,
        ...overrides,
    };
}

/** A JWT with the given claims; the signature is not checked by the client */
export function fakeToken(claims = { sub: 'user-1', role: 'user' }) {
    const b64 = (value) => btoa(JSON.stringify(value)).replace(/=+$/, '');
    return `${b64({ alg: 'HS256' })}.${b64(claims)}.signature`;
}

/** Mount with a fresh store and router; `signedIn` puts a token in the store */
export async function mountWith(component, { props = {}, path = '/', signedIn = false } = {}) {
    const pinia = createPinia();
    setActivePinia(pinia);
    const { useAuthStore } = await import('@/stores/auth.js');
    const auth = useAuthStore();
    if (signedIn) {
        auth.accessToken = fakeToken();
        auth.email = 'owner@example.com';
    }
    const router = createAppRouter(createMemoryHistory());
    await router.push(path);
    await router.isReady();
    const wrapper = mount(component, {
        props,
        global: { plugins: [pinia, router] },
        attachTo: document.body,
    });
    await flushPromises();
    return { wrapper, router, auth };
}

/** A fetch Response with JSON */
export function json(body, status = 200, headers = {}) {
    return new Response(JSON.stringify(body), {
        status,
        headers: { 'Content-Type': 'application/json', ...headers },
    });
}

export function problem(status, body = {}, headers = {}) {
    return new Response(
        JSON.stringify({
            type: `urn:pet-sitting:problem:${status}`,
            title: 'x',
            status,
            request_id: 'req-42',
            ...body,
        }),
        { status, headers: { 'Content-Type': 'application/problem+json', ...headers } },
    );
}
