import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';
import { HOST_ID, account, addPet, register, stay } from './helpers.js';

test.describe.configure({ mode: 'serial' });

const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'];
const dates = stay();
const query = `check_in=${dates.checkIn}&check_out=${dates.checkOut}`;

/** @type {import('@playwright/test').Page} */
let page;

async function audit(path, ready) {
    await page.goto(path);
    await ready();
    const { violations } = await new AxeBuilder({ page }).withTags(TAGS).analyze();
    expect(violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(', ')}`)).toEqual(
        [],
    );
}

test.beforeAll(async ({ browser }) => {
    // axe needs a page of its own context, not one from browser.newPage()
    const context = await browser.newContext();
    page = await context.newPage();
});
test.afterAll(() => page.context().close());

test('sign-in and registration, signed out', async () => {
    await audit('/login', () => page.getByRole('heading', { name: 'Вход' }).waitFor());
    await audit('/register', () => page.getByRole('heading', { name: 'Регистрация' }).waitFor());
});

test('search and host page, signed out', async () => {
    await audit(`/?${query}`, () => page.getByRole('article').first().waitFor());
    await audit(`/hosts/${HOST_ID}?${query}`, () =>
        page.getByRole('heading', { level: 1 }).waitFor(),
    );
});

test('pets, request form, my bookings and the cancel dialog, signed in', async () => {
    await register(page, account('a11y'));
    await addPet(page);
    await audit('/pets', () => page.getByRole('heading', { name: 'Питомцы' }).waitFor());
    await audit(`/hosts/${HOST_ID}?${query}`, () =>
        page.getByRole('button', { name: 'Отправить просьбу' }).waitFor(),
    );
    await page.getByRole('button', { name: 'Отправить просьбу' }).click();
    await page.waitForURL(/\/bookings/);
    await audit('/bookings', () => page.getByRole('article').first().waitFor());
    await page.getByRole('button', { name: 'Отменить просьбу' }).click();
    await page.getByRole('dialog').waitFor();
    const { violations } = await new AxeBuilder({ page }).withTags(TAGS).analyze();
    expect(violations).toEqual([]);
});

test('form errors are announced and tied to their fields', async () => {
    await page.goto('/pets');
    await page.getByRole('button', { name: 'Сохранить карточку' }).click();
    const summary = page.getByRole('alert');
    await expect(summary).toBeFocused();
    await expect(page.getByLabel('Порода')).toHaveAttribute('aria-invalid', 'true');
    const { violations } = await new AxeBuilder({ page }).withTags(TAGS).analyze();
    expect(violations).toEqual([]);
});
