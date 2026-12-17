import { describe, expect, it } from 'vitest';
import { formatRange, nightsBetween } from '@/utils/dates.js';
import { money, plural } from '@/utils/format.js';
import { safeNext } from '@/utils/redirect.js';

const plain = (s) => s.replace(/\u00a0/g, ' ');

describe('dates and words', () => {
    it('counts nights of [check_in, check_out) across the new year', () => {
        expect(nightsBetween('2026-12-24', '2027-01-02')).toBe(9);
    });

    it('writes a range short within a month and with years across them', () => {
        expect(plain(formatRange('2027-01-08', '2027-01-11', '2026-12-17'))).toBe(
            '8 – 11 янв 2027',
        );
        expect(plain(formatRange('2026-12-24', '2027-01-02', '2026-12-17'))).toBe(
            '24 дек 2026 – 2 янв 2027',
        );
        expect(plain(formatRange('2026-12-20', '2026-12-27', '2026-12-17'))).toBe('20 – 27 дек');
    });

    it('declines words and formats money with no-break spaces', () => {
        expect([1, 3, 9, 21].map((n) => plural(n, ['ночь', 'ночи', 'ночей']))).toEqual([
            'ночь',
            'ночи',
            'ночей',
            'ночь',
        ]);
        expect(plain(money(9000))).toBe('9 000 ₽');
    });

    it('lets ?next= lead only inside the site', () => {
        expect(safeNext('/bookings')).toBe('/bookings');
        expect(safeNext('//evil.example')).toBe('/');
        expect(safeNext('https://evil.example')).toBe('/');
    });
});
