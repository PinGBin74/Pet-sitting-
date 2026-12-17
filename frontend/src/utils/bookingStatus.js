import { formatDay, formatMoment, todayLocal } from './dates.js';

/**
 * How a booking is shown: its status in words, a line under it, whether it
 * can be cancelled, and the filter it belongs to. The status is an extensible
 * enum: an unknown one is shown as it came, with no actions (openapi.yaml).
 *
 * @param {import('@/api/bookings.js').Booking} booking
 * @returns {{ label: string, tone: 'wait'|'ok'|'stop'|'done'|'unknown', line?: string,
 *   cancel?: string, group: 'waiting'|'confirmed'|'past'|'other' }}
 */
export function describeBooking(booking, today = todayLocal()) {
    switch (booking.status) {
        case 'requested':
            return {
                label: 'Ждёт ответа',
                tone: 'wait',
                line: `Хозяин ответит до ${formatMoment(booking.expires_at)}`,
                cancel: 'Отменить просьбу',
                group: 'waiting',
            };
        case 'confirmed':
            if (booking.check_out <= today) {
                return {
                    label: 'Завершено',
                    tone: 'done',
                    line: `Забрали ${formatDay(booking.check_out)}`,
                    group: 'past',
                };
            }
            if (booking.check_in <= today) {
                return {
                    label: 'Идёт передержка',
                    tone: 'ok',
                    line: `Забрать ${formatDay(booking.check_out)}`,
                    group: 'confirmed',
                };
            }
            return {
                label: 'Подтверждено',
                tone: 'ok',
                cancel: 'Отменить бронь',
                group: 'confirmed',
            };
        case 'declined':
            return {
                label: 'Отклонено',
                tone: 'stop',
                line: 'Хозяин не смог принять на эти даты',
                group: 'past',
            };
        case 'cancelled':
            return {
                label: 'Отменено',
                tone: 'done',
                line: 'Вы отменили эту бронь',
                group: 'past',
            };
        case 'expired':
            return {
                label: 'Истекло',
                tone: 'done',
                line: 'Хозяин не ответил за 48 часов',
                group: 'past',
            };
        default:
            return { label: `Состояние: ${booking.status}`, tone: 'unknown', group: 'other' };
    }
}

export const FILTERS = [
    { id: 'all', label: 'Все' },
    { id: 'waiting', label: 'Ждут ответа' },
    { id: 'confirmed', label: 'Подтверждены' },
    { id: 'past', label: 'Прошлые' },
];
