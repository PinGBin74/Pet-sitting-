import { describe, expect, it } from 'vitest';
import { ContractError } from '@/api/errors.js';
import { validateResponse } from '@/api/validate.js';
import { booking } from './helpers.js';

describe('validateResponse', () => {
    it('accepts a booking status the client does not know yet', () => {
        const page = { items: [booking({ status: 'on_hold' })], next_cursor: null };
        expect(validateResponse('listBookings', page)).toBe(page);
    });

    it('keeps strict enums strict: an unknown token type is a contract error', () => {
        const token = { access_token: 'x', token_type: 'mac', expires_in: 900 };
        expect(() => validateResponse('issueToken', token)).toThrow(ContractError);
    });

    it('names the operation and the missing field', () => {
        const { status: _gone, ...broken } = booking();
        try {
            validateResponse('getBooking', broken, 'GET /v1/bookings/{id}');
            expect.unreachable();
        } catch (error) {
            expect(error.operation).toBe('GET /v1/bookings/{id}');
            expect(error.technical).toContain('status');
            expect(error.isRetryable).toBe(false);
        }
    });
});
