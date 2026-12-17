import { request } from './client.js';

/**
 * @typedef {object} Booking
 * @property {string} id
 * @property {string} host_id
 * @property {string} owner_id
 * @property {{ pet_id: string, species: string, breed: string, weight_kg: number,
 *   vaccinated_on: string, notes?: string }} pet  snapshot at request time
 * @property {string} check_in  YYYY-MM-DD
 * @property {string} check_out  YYYY-MM-DD, the day the pet is picked up
 * @property {'requested'|'confirmed'|'declined'|'cancelled'|'expired'|string} status
 *   extensible: an unknown value is shown as it is, with no actions
 * @property {string} requested_at
 * @property {string} expires_at  when an unanswered request lapses
 * @property {{ display_name: string, email: string }|null} counterpart_contact
 *   only after confirmation
 * @property {{ display_name: string, district: string, price_per_night: number }} [host]
 *   optional: added at the client's request
 */

/**
 * @param {{ hostId: string, petId: string, checkIn: string, checkOut: string }} booking
 * @param {string} idempotencyKey  one per submission of the form, not per call
 * @returns {Promise<Booking>}
 */
export const createBooking = ({ hostId, petId, checkIn, checkOut }, idempotencyKey) =>
    request('/v1/bookings', {
        method: 'POST',
        body: { host_id: hostId, pet_id: petId, check_in: checkIn, check_out: checkOut },
        idempotencyKey,
        schema: 'createBooking',
    });

/** @returns {Promise<{ items: Booking[], next_cursor: string|null }>} */
export const listMyBookings = (cursor) =>
    request('/v1/bookings', {
        query: { as: 'owner', limit: 100, cursor },
        schema: 'listBookings',
    });

/** @returns {Promise<Booking>} */
export const cancelBooking = (id) =>
    request(`/v1/bookings/${encodeURIComponent(id)}/cancellation`, {
        method: 'POST',
        body: {},
        schema: 'cancelBooking',
    });
