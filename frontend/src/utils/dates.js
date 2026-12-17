// Dates of a stay are calendar days, not instants: '2026-12-24' means that day
// in Omsk, whatever the time zone of the browser. They are parsed and
// formatted as local dates; toISOString() would shift them by the UTC offset.

const pad = (n) => String(n).padStart(2, '0');

/** @param {Date} date @returns {string} YYYY-MM-DD in local time */
export function toIsoDate(date) {
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

/** Today as YYYY-MM-DD in the user's time zone. */
export function todayLocal() {
    return toIsoDate(new Date());
}

/** @param {string} iso YYYY-MM-DD @returns {Date} local midnight */
export function parseIsoDate(iso) {
    const [y, m, d] = iso.split('-').map(Number);
    return new Date(y, m - 1, d);
}

export function isIsoDate(value) {
    return (
        typeof value === 'string' &&
        /^\d{4}-\d{2}-\d{2}$/.test(value) &&
        !Number.isNaN(parseIsoDate(value).getTime())
    );
}

export function addDays(iso, days) {
    const date = parseIsoDate(iso);
    date.setDate(date.getDate() + days);
    return toIsoDate(date);
}

/** Nights between check-in and check-out: the stay is [check_in, check_out). */
export function nightsBetween(checkIn, checkOut) {
    return Math.round((parseIsoDate(checkOut) - parseIsoDate(checkIn)) / 86_400_000);
}

const dayMonth = new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'long' });
const shortMonth = (date) =>
    new Intl.DateTimeFormat('ru-RU', { month: 'short' }).format(date).replace('.', '');

/** '24 декабря' */
export function formatDay(iso) {
    return dayMonth.format(parseIsoDate(iso));
}

/**
 * '24 дек 2026 – 2 янв 2027', '8 – 11 янв 2027'; the year is left out when
 * both days fall in the current year. Spaces inside a date do not break.
 */
export function formatRange(checkIn, checkOut, today = todayLocal()) {
    const a = parseIsoDate(checkIn);
    const b = parseIsoDate(checkOut);
    const thisYear = parseIsoDate(today).getFullYear();
    const showYear = a.getFullYear() !== thisYear || b.getFullYear() !== thisYear;
    const year = (date) => (showYear ? ` ${date.getFullYear()}` : '');
    const nb = (text) => text.replaceAll(' ', ' ');
    if (a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth()) {
        return `${a.getDate()} – ${nb(`${b.getDate()} ${shortMonth(b)}${year(b)}`)}`;
    }
    if (a.getFullYear() === b.getFullYear()) {
        return `${nb(`${a.getDate()} ${shortMonth(a)}`)} – ${nb(`${b.getDate()} ${shortMonth(b)}${year(b)}`)}`;
    }
    return `${nb(`${a.getDate()} ${shortMonth(a)}${year(a)}`)} – ${nb(`${b.getDate()} ${shortMonth(b)}${year(b)}`)}`;
}

/** '19 декабря, 14:00' for an instant, in the user's time zone. */
export function formatMoment(isoDateTime) {
    return new Intl.DateTimeFormat('ru-RU', {
        day: 'numeric',
        month: 'long',
        hour: '2-digit',
        minute: '2-digit',
    }).format(new Date(isoDateTime));
}
