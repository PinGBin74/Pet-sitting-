import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { createPinia, setActivePinia } from 'pinia';
import { request } from '@/api/client.js';
import { decodeClaims, useAuthStore } from '@/stores/auth.js';
import { fakeToken, json, problem } from './helpers.js';

const fresh = fakeToken({ sub: 'user-1' });

describe('auth store', () => {
    beforeEach(() => {
        localStorage.clear();
        setActivePinia(createPinia());
    });
    afterEach(() => vi.unstubAllGlobals());

    it('makes one refresh for three requests refused at the same time', async () => {
        const auth = useAuthStore();
        auth.accessToken = 'expired';
        let refreshes = 0;
        vi.stubGlobal(
            'fetch',
            vi.fn(async (url, init) => {
                if (url.endsWith('/v1/auth/refresh')) {
                    refreshes += 1;
                    await new Promise((r) => setTimeout(r, 5));
                    return json({ access_token: fresh, token_type: 'bearer', expires_in: 900 });
                }
                return init.headers.Authorization === `Bearer ${fresh}`
                    ? json({ items: [], next_cursor: null })
                    : problem(401);
            }),
        );
        await Promise.all([request('/v1/pets'), request('/v1/pets'), request('/v1/pets')]);
        expect(refreshes).toBe(1);
        expect(auth.accessToken).toBe(fresh);
    });

    it('keeps the session when the refresh fails on the network', async () => {
        const auth = useAuthStore();
        auth.accessToken = 'expired';
        auth.email = 'owner@example.com';
        localStorage.setItem('pet-sitting.account', 'owner@example.com');
        vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));
        await expect(auth.refresh()).rejects.toMatchObject({ kind: 'network' });
        expect(auth.email).toBe('owner@example.com');
        expect(localStorage.getItem('pet-sitting.account')).toBe('owner@example.com');
    });

    it('ends the session when the refresh token is refused', async () => {
        const auth = useAuthStore();
        auth.accessToken = 'expired';
        auth.email = 'owner@example.com';
        vi.stubGlobal('fetch', vi.fn().mockResolvedValue(problem(401)));
        await expect(auth.refresh()).rejects.toMatchObject({ status: 401 });
        expect(auth.isAuthenticated).toBe(false);
        expect(auth.email).toBe(null);
    });

    it('signs in without writing any token to storage', async () => {
        const auth = useAuthStore();
        vi.stubGlobal(
            'fetch',
            vi
                .fn()
                .mockResolvedValue(
                    json({ access_token: fresh, token_type: 'bearer', expires_in: 900 }),
                ),
        );
        await auth.login('owner@example.com', 'password1234');
        expect(auth.userId).toBe('user-1');
        expect(JSON.stringify({ ...localStorage })).not.toContain(fresh);
    });

    it('signs out locally even when the server cannot be reached', async () => {
        const auth = useAuthStore();
        auth.accessToken = fresh;
        auth.email = 'owner@example.com';
        vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));
        await auth.logout();
        expect(auth.isAuthenticated).toBe(false);
    });

    it('reads the subject of a token and survives a broken one', () => {
        expect(decodeClaims(fakeToken({ sub: 'abc', role: 'user' })).sub).toBe('abc');
        expect(decodeClaims('not-a-token')).toEqual({});
    });
});
