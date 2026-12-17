// Who is signed in, and the tokens.
//
// The access token lives only in memory: a script injected into the page can
// read localStorage, but not a variable that is gone after a reload. The
// refresh token never reaches the script at all: the API sets it as an
// HttpOnly cookie (ADR-0004), and a reload restores the session through
// POST /v1/auth/refresh. Trade-offs: ADR-0009.
import { defineStore } from 'pinia';
import { computed, ref } from 'vue';
import { issueToken, refreshToken, revokeSession } from '@/api/auth.js';
import { setAuthHandlers } from '@/api/client.js';
import { ApiError } from '@/api/errors.js';

/** Only the address shown in the header; no token is ever written to storage. */
const ACCOUNT_KEY = 'pet-sitting.account';

/**
 * The `sub` and `role` claims of a JWT, read without checking the signature:
 * the server checks it, the client only needs to know who is signed in.
 * @returns {{ sub?: string, role?: string }}
 */
export function decodeClaims(token) {
    try {
        const part = token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/');
        const json = new TextDecoder().decode(Uint8Array.from(atob(part), (c) => c.charCodeAt(0)));
        return JSON.parse(json);
    } catch {
        return {};
    }
}

export const useAuthStore = defineStore('auth', () => {
    const accessToken = ref(null);
    const email = ref(localStorage.getItem(ACCOUNT_KEY));

    const isAuthenticated = computed(() => accessToken.value !== null);
    const userId = computed(() => (accessToken.value ? decodeClaims(accessToken.value).sub : null));

    let refreshing = null;
    let restoring = null;

    function endSession() {
        accessToken.value = null;
        email.value = null;
        localStorage.removeItem(ACCOUNT_KEY);
    }

    /**
     * Get a new access token. Requests that fail with 401 at the same time
     * share one refresh: the refresh token is single-use, and a second refresh
     * with it would be refused and end the session.
     */
    function refresh() {
        refreshing ??= (async () => {
            try {
                accessToken.value = (await refreshToken()).access_token;
            } catch (error) {
                // Only a refused refresh token ends the session. A network failure or
                // an unavailable server says nothing about it: the user stays signed in.
                if (error instanceof ApiError && error.status === 401) endSession();
                throw error;
            } finally {
                refreshing = null;
            }
        })();
        return refreshing;
    }

    /** After a reload: restore the session from the refresh cookie, once. */
    function restore() {
        if (isAuthenticated.value || !email.value) return Promise.resolve();
        restoring ??= refresh()
            .catch(() => {})
            .finally(() => {
                restoring = null;
            });
        return restoring;
    }

    async function login(address, password) {
        const token = await issueToken(address, password);
        accessToken.value = token.access_token;
        email.value = address;
        localStorage.setItem(ACCOUNT_KEY, address);
    }

    async function logout() {
        try {
            await revokeSession();
        } catch {
            // Signed out here either way. The access token cannot be revoked and
            // stays valid for up to 15 minutes (ADR-0004).
        } finally {
            endSession();
        }
    }

    setAuthHandlers({ token: () => accessToken.value, refresh });

    return { accessToken, email, isAuthenticated, userId, refresh, restore, login, logout };
});
