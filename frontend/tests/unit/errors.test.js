import { describe, expect, it } from 'vitest';
import { ApiError, OFFLINE, UNAVAILABLE, USER_MESSAGES } from '@/api/errors.js';

const problem = (status, type) => new ApiError({ status, kind: 'problem', type });

describe('ApiError', () => {
    it('speaks by the problem type, not by the English detail', () => {
        const error = problem(409, 'https://petsitting.example/problems/capacity-exceeded');
        expect(error.userMessage).toBe(USER_MESSAGES['capacity-exceeded']);
    });

    it('falls back to the status when the type is generic', () => {
        expect(problem(404, 'urn:pet-sitting:problem:404').userMessage).toBe(
            USER_MESSAGES['not-found'],
        );
        expect(problem(503, 'urn:pet-sitting:problem:503').userMessage).toBe(UNAVAILABLE);
    });

    it('offers a retry only when repeating can help', () => {
        expect(problem(503).isRetryable).toBe(true);
        expect(problem(429).isRetryable).toBe(true);
        expect(new ApiError({ status: 0, kind: 'network' }).isRetryable).toBe(true);
        expect(problem(422).isRetryable).toBe(false);
        expect(problem(409).isRetryable).toBe(false);
        expect(new ApiError({ status: 0, kind: 'network' }).userMessage).toBe(OFFLINE);
    });
});
