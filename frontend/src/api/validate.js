import { ContractError } from './errors.js';
// Compiled from openapi.yaml by npm run schemas: no new Function() at run
// time, which the page's Content-Security-Policy would refuse
import * as validators from './validators.js';

/**
 * Check a server response against its schema from openapi.yaml.
 *
 * @param {string} name  operationId (searchHosts) or component (Booking)
 * @param {unknown} payload
 * @param {string} [operation]  for the message: 'GET /v1/hosts'
 * @returns {unknown} the payload, unchanged
 * @throws {ContractError} on any mismatch: never rendered as blank
 */
export function validateResponse(name, payload, operation = name) {
    const validate = validators[name];
    if (!validate) throw new Error(`Схема ${name} отсутствует в openapi.yaml`);
    if (!validate(payload)) throw new ContractError(operation, validate.errors);
    return payload;
}
