import { defineConfig, devices } from '@playwright/test';

// Runs against the environment from compose.yaml: docker compose up -d
export default defineConfig({
    testDir: 'tests/e2e',
    timeout: 30_000,
    fullyParallel: false,
    workers: 1, // one account per file, and sign-in is limited to 5 a minute
    retries: process.env.CI ? 1 : 0,
    reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',
    use: {
        baseURL: process.env.E2E_BASE_URL ?? 'http://localhost:3001',
        locale: 'ru-RU',
        timezoneId: 'Asia/Omsk',
        trace: 'retain-on-failure',
        screenshot: 'only-on-failure',
    },
    projects: [
        { name: 'e2e', testMatch: /booking\.spec\.js/, use: { ...devices['Desktop Chrome'] } },
        { name: 'a11y', testMatch: /a11y\.spec\.js/, use: { ...devices['Desktop Chrome'] } },
    ],
});
