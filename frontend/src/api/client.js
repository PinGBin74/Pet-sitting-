// The one way the client talks to the API. Every call gets the same time
// limit, token handling, error translation and schema check.
import { ApiError } from './errors.js';
import { validateResponse } from './validate.js';

/** Relative by default: nginx (and the dev server) forward /api to the API. */
export const API_BASE = import.meta.env?.VITE_API_BASE_URL ?? '/api';
export const TIMEOUT_MS = 10_000;

/**
 * Set by the auth store, so that this module does not import it back.
 * @type {{ token: () => string|null, refresh: () => Promise<void> }}
 */
let auth = { token: () => null, refresh: async () => {} };

export function setAuthHandlers(handlers) {
    auth = handlers;
}

/**
 * @param {string} path  '/v1/hosts'
 * @param {object} [options]
 * @param {string} [options.method]
 * @param {object} [options.query]  undefined and null values are skipped
 * @param {unknown} [options.body]  sent as JSON
 * @param {string} [options.schema]  operationId to check the response against
 * @param {string} [options.idempotencyKey]  made by the form, once per submission
 * @param {boolean} [options.auth]  send the access token; default true
 * @param {AbortSignal} [options.signal]
 * @param {boolean} [options.retried]  internal: the one retry after a refresh
 * @returns {Promise<any>} parsed and checked body, or null for 204
 */
export async function request(path, options = {}) {
    const {
        method = 'GET',
        query,
        body,
        schema,
        idempotencyKey,
        signal,
        retried = false,
    } = options;
    const withAuth = options.auth !== false;

    const headers = { Accept: 'application/json' };
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    if (idempotencyKey) headers['Idempotency-Key'] = idempotencyKey;
    const token = withAuth ? auth.token() : null;
    if (token) headers.Authorization = `Bearer ${token}`;

    const timeout = new AbortController();
    const timer = setTimeout(() => timeout.abort(), TIMEOUT_MS);
    let response;
    try {
        response = await fetch(API_BASE + path + queryString(query), {
            method,
            headers,
            body: body === undefined ? undefined : JSON.stringify(body),
            credentials: 'same-origin',
            signal: signal ? AbortSignal.any([signal, timeout.signal]) : timeout.signal,
        });
    } catch (caught) {
        if (signal?.aborted) throw caught; // the caller cancelled: not an error to show
        throw new ApiError({ status: 0, kind: timeout.signal.aborted ? 'timeout' : 'network' });
    } finally {
        clearTimeout(timer);
    }

    // An expired access token: refresh once and repeat with the new one.
    // `retried` stops a loop when the new token is refused as well.
    if (response.status === 401 && token && !retried) {
        await auth.refresh();
        return request(path, { ...options, retried: true });
    }

    if (!response.ok) throw await toApiError(response);
    if (response.status === 204) return null;

    const data = await response.json();
    return schema ? validateResponse(schema, data, `${method} ${path.split('?')[0]}`) : data;
}

function queryString(query) {
    if (!query) return '';
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(query)) {
        if (value !== undefined && value !== null && value !== '') params.set(key, String(value));
    }
    const text = params.toString();
    return text ? `?${text}` : '';
}

async function toApiError(response) {
    const retryAfter = Number(response.headers.get('Retry-After')) || undefined;
    const requestId = response.headers.get('X-Request-ID') ?? undefined;
    const isProblem = response.headers.get('Content-Type')?.includes('application/problem+json');
    if (isProblem) {
        try {
            const problem = await response.json();
            return new ApiError({
                status: response.status,
                kind: 'problem',
                type: problem.type,
                detail: problem.detail,
                requestId: problem.request_id ?? requestId,
                fieldErrors: Array.isArray(problem.errors) ? problem.errors : [],
                retryAfter,
            });
        } catch {
            // A broken problem body is still the same failure
        }
    }
    // No problem body: a proxy answered (502/504 from nginx when the API is down)
    return new ApiError({ status: response.status, kind: 'http', requestId, retryAfter });
}
