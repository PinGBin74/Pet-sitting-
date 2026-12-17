import { createApp, watch } from 'vue';
import { createPinia } from 'pinia';
import App from './App.vue';
import { createAppRouter } from './router/index.js';
import { useAuthStore } from './stores/auth.js';
import './assets/main.css';

const app = createApp(App);
app.use(createPinia());
const router = createAppRouter();
app.use(router);

// The session ended (the refresh token was refused): leave a page that needs it
const auth = useAuthStore();
watch(
    () => auth.isAuthenticated,
    (signedIn) => {
        const current = router.currentRoute.value;
        if (!signedIn && current.meta.requiresAuth) {
            router.replace({ name: 'login', query: { next: current.fullPath } });
        }
    },
);

app.mount('#app');
