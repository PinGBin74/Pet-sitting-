/** A new account for one test file: the seeds have no passwords */
export function account(name) {
    const run = `${name}-${Date.now().toString(36)}`;
    return { email: `${run}@example.com`, password: `${run}-password`, name: 'Анна' };
}

const day = (offset) => {
    const d = new Date();
    d.setDate(d.getDate() + offset);
    return d.toISOString().slice(0, 10);
};

/**
 * A stay far ahead and different on every run, so the host is never full.
 * `after` nights later than the first one: a second stay that does not overlap.
 */
export function stay(after = 0) {
    const start = 200 + (Date.now() % 500) + after;
    return { checkIn: day(start), checkOut: day(start + 3) };
}

export const HOST_ID = 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbb1'; // seeds/02_hosts.sql

export async function register(page, { email, password, name }, next = '/pets') {
    await page.goto(`/register?next=${encodeURIComponent(next)}`);
    await page.getByLabel('Имя').fill(name);
    await page.getByLabel('Почта').fill(email);
    await page.getByLabel('Пароль').fill(password);
    await page.getByRole('button', { name: 'Создать учётную запись' }).click();
    await page.waitForURL(`**${next}`);
}

export async function addPet(page) {
    await page.goto('/pets');
    await page.getByLabel('Собака').check();
    await page.getByLabel('Порода').fill('Корги');
    await page.getByLabel('Вес, кг').fill('11,5');
    await page.getByLabel('Последняя прививка').fill('2026-11-03');
    await page.getByRole('button', { name: 'Сохранить карточку' }).click();
    await page.getByRole('status').filter({ hasText: 'Карточка заведена' }).waitFor();
}
