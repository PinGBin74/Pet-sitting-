import { createRouter, createWebHistory } from 'vue-router';
import { useAuthStore } from '@/stores/auth.js';
import SearchView from '@/views/SearchView.vue';

export const routes = [
    {
        path: '/',
        name: 'search',
        component: SearchView,
        meta: { title: 'Найти передержку', section: 'search' },
    },
    {
        path: '/hosts/:id',
        name: 'host',
        component: () => import('@/views/HostView.vue'),
        meta: { title: 'Объявление', section: 'search' },
    },
    {
        path: '/bookings',
        name: 'bookings',
        component: () => import('@/views/BookingsView.vue'),
        meta: { title: 'Мои брони', section: 'bookings', requiresAuth: true },
    },
    {
        path: '/pets',
        name: 'pets',
        component: () => import('@/views/PetsView.vue'),
        meta: { title: 'Питомцы', section: 'pets', requiresAuth: true },
    },
    {
        path: '/login',
        name: 'login',
        component: () => import('@/views/LoginView.vue'),
        meta: { title: 'Вход', bare: true },
    },
    {
        path: '/register',
        name: 'register',
        component: () => import('@/views/RegisterView.vue'),
        meta: { title: 'Регистрация', bare: true },
    },
    {
        path: '/:rest(.*)*',
        name: 'not-found',
        component: () => import('@/views/NotFoundView.vue'),
        meta: { title: 'Страница не найдена' },
    },
];

export function createAppRouter(history = createWebHistory()) {
    const router = createRouter({
        history,
        routes,
        scrollBehavior: (_to, _from, saved) => saved ?? { top: 0 },
    });

    router.beforeEach(async (to) => {
        const auth = useAuthStore();
        // An open page does not wait for the session: it renders at once and
        // the header updates when the refresh answers. A closed page waits.
        if (!to.meta.requiresAuth) {
            auth.restore();
            return;
        }
        await auth.restore();
        if (!auth.isAuthenticated) {
            return { name: 'login', query: { next: to.fullPath } };
        }
    });

    router.afterEach((to) => {
        document.title = `${to.meta.title} — Передержка рядом`;
    });

    return router;
}
