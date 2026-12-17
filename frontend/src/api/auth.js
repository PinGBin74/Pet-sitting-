import { request } from './client.js';

/** @typedef {{ access_token: string, token_type: 'bearer', expires_in: number }} AccessToken */

/** @returns {Promise<AccessToken>} the refresh token comes as an HttpOnly cookie */
export const issueToken = (email, password) =>
    request('/v1/auth/token', {
        method: 'POST',
        body: { email, password },
        auth: false,
        schema: 'issueToken',
    });

/** @returns {Promise<AccessToken>} uses the refresh cookie and replaces it */
export const refreshToken = () =>
    request('/v1/auth/refresh', { method: 'POST', auth: false, schema: 'refreshToken' });

export const revokeSession = () => request('/v1/auth/logout', { method: 'POST' });

/**
 * @typedef {object} User
 * @property {string} id
 * @property {string} email
 * @property {string} display_name
 * @property {'user'|'moderator'|string} role  unknown roles count as user
 */

/** @returns {Promise<User>} */
export const registerUser = ({ email, password, displayName }) =>
    request('/v1/users', {
        method: 'POST',
        body: { email, password, display_name: displayName },
        auth: false,
        schema: 'registerUser',
    });
