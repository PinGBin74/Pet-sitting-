import { describe, expect, it, vi } from 'vitest';
import BookingsView from '@/views/BookingsView.vue';
import { booking, mountWith } from './helpers.js';
import { describeBooking } from '@/utils/bookingStatus.js';

vi.mock('@/api/bookings.js', () => ({ listMyBookings: vi.fn(), cancelBooking: vi.fn() }));
const { listMyBookings } = await import('@/api/bookings.js');

describe('BookingsView', () => {
    it('shows a booking with an unknown status as it is, with no actions', async () => {
        listMyBookings.mockResolvedValue({
            items: [booking({ status: 'on_hold' }), booking({ id: 'b2', status: 'requested' })],
            next_cursor: null,
        });
        const { wrapper } = await mountWith(BookingsView, { path: '/bookings', signedIn: true });
        const rows = wrapper.findAll('article');
        expect(rows).toHaveLength(2);
        expect(rows[0].text()).toContain('Состояние: on_hold');
        expect(rows[0].find('button').exists()).toBe(false);
        expect(rows[1].get('button').text()).toBe('Отменить просьбу');
    });

    it('has an action when there are no bookings at all', async () => {
        listMyBookings.mockResolvedValue({ items: [], next_cursor: null });
        const { wrapper } = await mountWith(BookingsView, { path: '/bookings', signedIn: true });
        expect(wrapper.get('a.btn').text()).toBe('Найти передержку');
    });

    it('a confirmed stay that is over reads as finished, not as confirmed', () => {
        const view = describeBooking(
            booking({ status: 'confirmed', check_in: '2026-11-02', check_out: '2026-11-08' }),
            '2026-12-17',
        );
        expect(view).toMatchObject({ label: 'Завершено', group: 'past' });
        expect(view.cancel).toBeUndefined();
    });
});
