<script setup>
import { computed, nextTick, reactive, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { registerUser } from '@/api/auth.js';
import { ApiError } from '@/api/errors.js';
import AuthLayout from '@/components/AuthLayout.vue';
import { useAuthStore } from '@/stores/auth.js';
import { safeNext } from '@/utils/redirect.js';

const auth = useAuthStore();
const route = useRoute();
const router = useRouter();

const form = reactive({ displayName: '', email: '', password: '' });
const errors = ref({});
const failure = ref(null);
const sending = ref(false);
const alertBox = ref(null);

// The API names fields in snake_case; only one of them differs from the form
const formField = (field) => (field === 'display_name' ? 'displayName' : field);

function validate() {
    const found = {};
    if (!form.displayName.trim()) found.displayName = 'Укажите имя: его увидит хозяин';
    if (!/^\S+@\S+\.\S+$/.test(form.email.trim()))
        found.email = 'Укажите почту, например anna@mail.ru';
    if (form.password.length < 8) found.password = 'Пароль — не короче 8 символов';
    return found;
}

async function submit() {
    if (sending.value) return;
    failure.value = null;
    errors.value = validate();
    if (!Object.keys(errors.value).length) {
        sending.value = true;
        try {
            const email = form.email.trim();
            await registerUser({
                email,
                password: form.password,
                displayName: form.displayName.trim(),
            });
            await auth.login(email, form.password);
            return router.replace(safeNext(route.query.next));
        } catch (error) {
            if (error instanceof ApiError && error.status === 422 && error.fieldErrors.length) {
                for (const { field } of error.fieldErrors) {
                    if (formField(field) in form)
                        errors.value[formField(field)] = 'Проверьте это поле';
                }
            }
            if (!Object.keys(errors.value).length) failure.value = error;
        } finally {
            sending.value = false;
        }
    }
    await nextTick();
    alertBox.value?.focus();
}

const errorList = computed(() => Object.entries(errors.value));
const describedBy = (field) => (errors.value[field] ? `reg-${field}-err` : undefined);
</script>

<template>
    <AuthLayout>
        <h1>Регистрация</h1>
        <p>Имя увидит хозяин, у которого вы попросите приютить питомца.</p>
        <div
            v-if="failure || errorList.length"
            ref="alertBox"
            class="summary"
            role="alert"
            tabindex="-1"
        >
            <p v-if="failure">{{ failure.userMessage }}</p>
            <ul v-else>
                <li v-for="[field, message] in errorList" :key="field">
                    <a :href="`#${ids[field]}`">{{ message }}</a>
                </li>
            </ul>
        </div>
        <form novalidate @submit.prevent="submit">
            <div class="field">
                <label for="reg-displayName">Имя</label>
                <input
                    id="reg-displayName"
                    v-model="form.displayName"
                    class="input"
                    autocomplete="given-name"
                    maxlength="80"
                    :aria-invalid="errors.displayName ? 'true' : undefined"
                    :aria-describedby="describedBy('displayName')"
                />
                <p v-if="errors.displayName" id="reg-displayName-err" class="err">
                    {{ errors.displayName }}
                </p>
            </div>
            <div class="field">
                <label for="reg-email">Почта</label>
                <input
                    id="reg-email"
                    v-model="form.email"
                    class="input"
                    type="email"
                    autocomplete="email"
                    :aria-invalid="errors.email ? 'true' : undefined"
                    :aria-describedby="describedBy('email')"
                />
                <p v-if="errors.email" id="reg-email-err" class="err">{{ errors.email }}</p>
            </div>
            <div class="field">
                <label for="reg-password">Пароль</label>
                <input
                    id="reg-password"
                    v-model="form.password"
                    class="input"
                    type="password"
                    autocomplete="new-password"
                    :aria-invalid="errors.password ? 'true' : undefined"
                    :aria-describedby="describedBy('password') ?? 'reg-password-hint'"
                />
                <span id="reg-password-hint" class="hint">Не короче 8 символов</span>
                <p v-if="errors.password" id="reg-password-err" class="err">
                    {{ errors.password }}
                </p>
            </div>
            <button class="btn" type="submit" style="margin-top: 8px" :disabled="sending">
                {{ sending ? 'Создаём…' : 'Создать учётную запись' }}
            </button>
        </form>
        <p class="note">
            Уже есть учётная запись?
            <RouterLink :to="{ name: 'login', query: route.query }">Войти</RouterLink>
        </p>
    </AuthLayout>
</template>
