import { request } from './client.js';

/**
 * @typedef {object} Pet
 * @property {string} id
 * @property {'cat'|'dog'|string} species  unknown species shown as «другое»
 * @property {string} breed
 * @property {number} weight_kg
 * @property {string} vaccinated_on  YYYY-MM-DD
 * @property {string} [notes]
 */

/** @returns {Promise<{ items: Pet[], next_cursor: string|null }>} */
export const listPets = () => request('/v1/pets', { query: { limit: 100 }, schema: 'listPets' });

/** @returns {Promise<Pet>} */
export const createPet = (pet) =>
    request('/v1/pets', { method: 'POST', body: pet, schema: 'createPet' });
