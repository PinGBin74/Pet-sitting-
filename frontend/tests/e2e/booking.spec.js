import { expect, test } from '@playwright/test';
import { HOST_ID, account, addPet, register, stay } from './helpers.js';

// One account for the file: sign-in is limited, and every test needs a pet
test.describe.configure({ mode: 'serial' });

/** @type {import('@playwright/test').Page} */
let page;
const dates = stay();

test.beforeAll(async ({ browser }) => {
    // axe needs a page of its own context, not one from browser.newPage()
    const context = await browser.newContext();
    page = await context.newPage();
    await register(page, account('e2e'));
    await addPet(page);
});
test.afterAll(() => page.context().close());

test('search → host → request → my bookings → cancel, without a mouse at the end', async () => {
    await page.goto(`/?district=Центральный&check_in=${dates.checkIn}&check_out=${dates.checkOut}`);
    const notice = page.getByRole('article').filter({ hasText: 'Свободно мест' }).first();
    await expect(notice).toBeVisible();
    await notice.getByRole('link', { name: 'Открыть объявление' }).click();

    await expect(page.getByRole('heading', { level: 1 })).toContainText('Центральный район');
    await expect(page.getByLabel('Заезд')).toHaveValue(dates.checkIn);
    await expect(page.getByRole('radio', { name: /Корги/ })).toBeChecked();
    await page.getByRole('button', { name: 'Отправить просьбу' }).click();

    await expect(page).toHaveURL(/\/bookings\?sent=/);
    await expect(page.getByRole('status').filter({ hasText: 'Просьба отправлена' })).toBeVisible();
    const booking = page.getByRole('article').filter({ hasText: 'Ждёт ответа' }).first();
    await expect(booking).toContainText('Центральный район');

    // Cancel with the keyboard: Enter opens the dialog, Escape closes it and
    // focus returns; then Tab to the confirmation and Enter
    const cancel = booking.getByRole('button', { name: 'Отменить просьбу' });
    await cancel.focus();
    await page.keyboard.press('Enter');
    const dialog = page.getByRole('dialog');
    await expect(dialog).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(dialog).toBeHidden();
    await expect(cancel).toBeFocused();
    await page.keyboard.press('Enter');
    await page.keyboard.press('Tab');
    await page.keyboard.press('Enter');
    await expect(page.getByRole('article').first()).toContainText('Отменено');
});

test('a double click on «Отправить просьбу» makes one booking', async () => {
    let posts = 0;
    page.on('request', (request) => {
        if (request.method() === 'POST' && request.url().endsWith('/api/v1/bookings')) posts += 1;
    });
    const later = stay(10);
    await page.goto(`/hosts/${HOST_ID}?check_in=${later.checkIn}&check_out=${later.checkOut}`);
    await page.getByRole('button', { name: 'Отправить просьбу' }).dblclick();
    await expect(page).toHaveURL(/\/bookings\?sent=/);
    expect(posts).toBe(1);
    await expect(page.getByRole('article').filter({ hasText: 'Ждёт ответа' })).toHaveCount(1);
});

test('a response that breaks the contract is refused, not drawn blank', async () => {
    await page.route('**/api/v1/hosts?*', async (route) => {
        const response = await route.fetch();
        const body = await response.json();
        for (const host of body.items) {
            host.pricePerNight = host.price_per_night;
            delete host.price_per_night;
        }
        await route.fulfill({ response, json: body });
    });
    await page.goto(`/?check_in=${dates.checkIn}&check_out=${dates.checkOut}`);
    const alert = page.getByRole('alert');
    await expect(alert).toContainText('не так, как договаривались');
    await expect(alert).toContainText('price_per_night');
    await expect(alert.getByRole('button', { name: 'Повторить' })).toHaveCount(0);
    await page.unroute('**/api/v1/hosts?*');
});

test('a stopped API behind nginx: «server unavailable» with a retry that works', async () => {
    let failing = true;
    await page.route('**/api/v1/hosts?*', (route) =>
        failing
            ? route.fulfill({ status: 502, contentType: 'text/html', body: '<h1>502</h1>' })
            : route.fallback(),
    );
    await page.goto(`/?check_in=${dates.checkIn}&check_out=${dates.checkOut}`);
    await expect(page.getByRole('alert')).toContainText('Сервер недоступен');
    failing = false;
    await page.getByRole('button', { name: 'Повторить' }).click();
    await expect(page.getByRole('article').first()).toBeVisible();
    await page.unroute('**/api/v1/hosts?*');
});
