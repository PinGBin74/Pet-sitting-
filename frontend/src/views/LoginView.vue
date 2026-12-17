<script setup>
import { nextTick, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import AuthLayout from '@/components/AuthLayout.vue';
import { useAuthStore } from '@/stores/auth.js';
import { safeNext } from '@/utils/redirect.js';

const auth = useAuthStore();
const route = useRoute();
const router = useRouter();

const email = ref('');
const password = ref('');
const errors = ref({});
const failure = ref(null);
const sending = ref(false);
const alertBox = ref(null);

async function submit() {
    if (sending.value) return;
    failure.value = null;
    errors.value = {};
    if (!email.value.trim()) errors.value.email = 'Укажите почту';
    if (!password.value) errors.value.password = 'Укажите пароль';
    if (!Object.keys(errors.value).length) {
        sending.value = true;
        try {
            await auth.login(email.value.trim(), password.value);
            return router.replace(safeNext(route.query.next));
        } catch (error) {
            failure.value = error;
        } finally {
            sending.value = false;
        }
    }
    await nextTick();
    alertBox.value?.focus();
}
</script>

<template>
    <AuthLayout>
        <h1>Вход</h1>
        <p>Чтобы просить приютить питомца и видеть свои брони.</p>
        <div v-if="failure" ref="alertBox" class="summary" role="alert" tabindex="-1">
            <p>{{ failure.userMessage }}</p>
        </div>
        <form novalidate @submit.prevent="submit">
            <div class="field">
                <label for="email">Почта</label>
                <input
                    id="email"
                    v-model="email"
                    class="input"
                    type="email"
                    autocomplete="email"
                    :aria-invalid="errors.email ? 'true' : undefined"
                    :aria-describedby="errors.email ? 'email-err' : undefined"
                />
                <p v-if="errors.email" id="email-err" class="err">{{ errors.email }}</p>
            </div>
            <div class="field">
                <label for="pass">Пароль</label>
                <input
                    id="pass"
                    v-model="password"
                    class="input"
                    type="password"
                    autocomplete="current-password"
                    :aria-invalid="errors.password ? 'true' : undefined"
                    :aria-describedby="errors.password ? 'pass-err' : undefined"
                />
                <p v-if="errors.password" id="pass-err" class="err">{{ errors.password }}</p>
            </div>
            <button class="btn" type="submit" style="margin-top: 8px" :disabled="sending">
                {{ sending ? 'Входим…' : 'Войти' }}
            </button>
        </form>
        <p class="note">
            Нет учётной записи?
            <RouterLink :to="{ name: 'register', query: route.query }"
                >Зарегистрироваться</RouterLink
            >
        </p>
    </AuthLayout>
</template>
