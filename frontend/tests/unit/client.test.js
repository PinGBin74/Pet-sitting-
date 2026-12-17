import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { request, setAuthHandlers } from '@/api/client.js';
import { ApiError, ContractError, UNAVAILABLE } from '@/api/errors.js';
import { HOST, booking, json, problem } from './helpers.js';

describe('client.request', () => {
    beforeEach(() => {
        setAuthHandlers({ token: () => null, refresh: async () => {} });
    });
    afterEach(() => vi.unstubAllGlobals());

    it('returns a response that matches the schema', async () => {
        vi.stubGlobal(
            'fetch',
            vi.fn().mockResolvedValue(json({ items: [HOST], next_cursor: null })),
        );
        const page = await request('/v1/hosts', { schema: 'searchHosts' });
        expect(page.items[0].id).toBe(HOST.id);
        expect(fetch.mock.calls[0][0]).toBe('/api/v1/hosts');
    });

    it('refuses a response without a required field instead of rendering it blank', async () => {
        const { check_in: _gone, ...renamed } = { ...booking(), checkIn: '2099-12-20' };
        vi.stubGlobal('fetch', vi.fn().mockResolvedValue(json(renamed, 201)));
        const call = request('/v1/bookings', { method: 'POST', body: {}, schema: 'createBooking' });
        await expect(call).rejects.toBeInstanceOf(ContractError);
        await expect(call).rejects.toMatchObject({
            technical: 'в / нет обязательного поля check_in',
        });
    });

    it('turns a 502 without a problem body into "server unavailable" with a retry', async () => {
        vi.stubGlobal(
            'fetch',
            vi.fn().mockResolvedValue(new Response('<html>Bad Gateway</html>', { status: 502 })),
        );
        const error = await request('/v1/hosts').catch((e) => e);
        expect(error).toBeInstanceOf(ApiError);
        expect(error.userMessage).toBe(UNAVAILABLE);
        expect(error.isRetryable).toBe(true);
    });

    it('turns a network failure into status 0, retryable', async () => {
        vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));
        const error = await request('/v1/hosts').catch((e) => e);
        expect(error).toMatchObject({ status: 0, kind: 'network', isRetryable: true });
    });

    it('gives up after the time limit', async () => {
        vi.useFakeTimers();
        vi.stubGlobal(
            'fetch',
            vi.fn(
                (_url, { signal }) =>
                    new Promise((_, reject) =>
                        signal.addEventListener('abort', () => reject(signal.reason)),
                    ),
            ),
        );
        const call = request('/v1/hosts').catch((e) => e);
        await vi.advanceTimersByTimeAsync(10_000);
        expect(await call).toMatchObject({ kind: 'timeout', isRetryable: true });
        vi.useRealTimers();
    });

    it('keeps the request id and the field errors of a problem', async () => {
        vi.stubGlobal(
            'fetch',
            vi
                .fn()
                .mockResolvedValue(
                    problem(422, { errors: [{ field: 'check_out', message: 'Invalid value' }] }),
                ),
        );
        const error = await request('/v1/bookings', { method: 'POST', body: {} }).catch((e) => e);
        expect(error.requestId).toBe('req-42');
        expect(error.fieldErrors).toEqual([{ field: 'check_out', message: 'Invalid value' }]);
        expect(error.isRetryable).toBe(false);
    });

    it('sends the Idempotency-Key it is given', async () => {
        vi.stubGlobal('fetch', vi.fn().mockResolvedValue(json(booking(), 201)));
        await request('/v1/bookings', { method: 'POST', body: {}, idempotencyKey: 'same-intent' });
        expect(fetch.mock.calls[0][1].headers['Idempotency-Key']).toBe('same-intent');
    });

    it('after a 401 refreshes once and repeats the request with the new token', async () => {
        let token = 'old';
        const refresh = vi.fn(async () => {
            token = 'new';
        });
        setAuthHandlers({ token: () => token, refresh });
        vi.stubGlobal(
            'fetch',
            vi
                .fn()
                .mockResolvedValueOnce(problem(401))
                .mockResolvedValueOnce(json({ items: [], next_cursor: null })),
        );
        await request('/v1/pets');
        expect(refresh).toHaveBeenCalledTimes(1);
        expect(fetch.mock.calls[1][1].headers.Authorization).toBe('Bearer new');
    });

    it('does not loop when the repeated request is refused too', async () => {
        const refresh = vi.fn(async () => {});
        setAuthHandlers({ token: () => 'token', refresh });
        vi.stubGlobal(
            'fetch',
            vi.fn(async () => problem(401)),
        );
        const error = await request('/v1/pets').catch((e) => e);
        expect(error.status).toBe(401);
        expect(refresh).toHaveBeenCalledTimes(1);
        expect(fetch).toHaveBeenCalledTimes(2);
    });
});
