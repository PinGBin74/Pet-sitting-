/**
 * One Idempotency-Key per intent to submit a form.
 *
 * Submitting the same data again (a double click, a retry after the network
 * failed) reuses the key, so the server returns the booking it already made
 * instead of making a second one. Changed data is a new intent: a new key.
 */
export function useIdempotencyKey() {
    let fingerprint = null;
    let key = null;
    return function keyFor(payload) {
        const next = JSON.stringify(payload);
        if (next !== fingerprint) {
            fingerprint = next;
            key = crypto.randomUUID();
        }
        return key;
    };
}
