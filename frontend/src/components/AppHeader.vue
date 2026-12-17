<script setup>
import { useRoute, useRouter } from 'vue-router';
import { useAuthStore } from '@/stores/auth.js';
import logo from '@/assets/logo.svg';
import SectionLinks from './SectionLinks.vue';

const auth = useAuthStore();
const route = useRoute();
const router = useRouter();

async function logout() {
    await auth.logout();
    if (route.meta.requiresAuth) router.replace({ name: 'search' });
}
</script>

<template>
    <header class="top">
        <RouterLink class="logo" :to="{ name: 'search' }">
            <img class="logo-img" :src="logo" alt="Передержка рядом" /><small>Омск</small>
        </RouterLink>
        <SectionLinks class="nav" />
        <div class="account">
            <template v-if="auth.isAuthenticated">
                <span>Вы вошли как</span> <b>{{ auth.email }}</b>
                <button type="button" @click="logout">Выйти</button>
            </template>
            <RouterLink
                v-else-if="route.name !== 'login'"
                class="text-link"
                :to="{ name: 'login', query: { next: route.fullPath } }"
            >
                Войти
            </RouterLink>
        </div>
    </header>
</template>
