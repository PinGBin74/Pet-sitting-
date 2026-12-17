import { fileURLToPath, URL } from 'node:url';
import { defineConfig } from 'vite';
import vue from '@vitejs/plugin-vue';

// In development the API runs on :8080 and the page on :5173. The proxy keeps
// the address relative (/api), the same as behind nginx, so cookies and CORS
// behave the same in both places.
export default defineConfig({
    plugins: [vue()],
    resolve: {
        alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
    },
    server: {
        proxy: {
            '/api': {
                target: process.env.API_PROXY_TARGET ?? 'http://localhost:8080',
                changeOrigin: true,
                rewrite: (path) => path.replace(/^\/api/, ''),
                // The refresh cookie is issued for /v1/auth; the page sees it under /api/v1/auth
                cookiePathRewrite: { '/v1/auth': '/api/v1/auth' },
            },
        },
    },
});
