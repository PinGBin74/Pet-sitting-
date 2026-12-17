import { request } from './client.js';

/**
 * @typedef {object} HostPublic
 * @property {string} id
 * @property {string} district
 * @property {number} price_per_night  roubles
 * @property {number} capacity  pets at a time
 * @property {string} [about]
 * @property {string[]} photo_ids
 * @property {number|null} rating  null until the first review
 * @property {number} reviews_count
 * @property {string} [display_name]  optional: added at the client's request
 * @property {number} [free_places]  optional, search only: free for the whole stay
 */

/**
 * @returns {Promise<{ items: HostPublic[], next_cursor: string|null }>}
 */
export const searchHosts = ({ district, checkIn, checkOut, cursor }, signal) =>
    request('/v1/hosts', {
        query: { district, check_in: checkIn, check_out: checkOut, cursor },
        auth: false,
        schema: 'searchHosts',
        signal,
    });

/** @returns {Promise<HostPublic>} */
export const getHost = (id) =>
    request(`/v1/hosts/${encodeURIComponent(id)}`, { auth: false, schema: 'getHost' });
