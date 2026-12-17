<script setup>
import { computed, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { getHost } from '@/api/hosts.js';
import { useAsyncState } from '@/composables/useAsyncState.js';
import AsyncBoundary from '@/components/AsyncBoundary.vue';
import BookingForm from '@/components/BookingForm.vue';
import { formatDay, isIsoDate } from '@/utils/dates.js';
import { money, number, plural } from '@/utils/format.js';

const route = useRoute();
const router = useRouter();
const host = useAsyncState(getHost);
watch(
    () => route.params.id,
    (id) => id && host.run(id),
    { immediate: true },
);

const h = computed(() => host.data.value);
const name = computed(() => h.value?.display_name ?? 'Хозяин');
const q = (key) => (typeof route.query[key] === 'string' ? route.query[key] : '');
const backQuery = computed(() =>
    Object.fromEntries(['check_in', 'check_out', 'pet'].filter(q).map((k) => [k, q(k)])),
);
const backText = computed(() =>
    isIsoDate(q('check_in')) && isIsoDate(q('check_out'))
        ? `Назад к объявлениям на ${formatDay(q('check_in'))} – ${formatDay(q('check_out'))}`
        : 'Назад к объявлениям',
);
const searchLink = computed(() => ({
    name: 'search',
    query: { ...backQuery.value, ...(h.value ? { district: h.value.district } : {}) },
}));

watch(h, (value) => {
    if (value) document.title = `${name.value} — Передержка рядом`;
});

const rating = computed(() => {
    if (!h.value || h.value.rating === null) return 'Отзывов пока нет';
    const n = h.value.reviews_count;
    return `Оценка ${number(h.value.rating)} по ${n} ${plural(n, ['отзыву', 'отзывам', 'отзывам'])}`;
});
const places = computed(() => {
    const n = h.value?.capacity ?? 0;
    return `одновременно не больше ${n} ${plural(n, ['питомца', 'питомцев', 'питомцев'])}`;
});

function sent(booking) {
    router.push({ name: 'bookings', query: { sent: booking.id } });
}
</script>

<template>
    <main id="main" class="page" tabindex="-1">
        <RouterLink class="back" :to="searchLink">{{ backText }}</RouterLink>
        <AsyncBoundary
            :is-loading="host.isLoading.value"
            :error="host.error.value"
            loading-text="Загружаем объявление"
            error-title="Объявление не загрузилось"
            @retry="host.run(route.params.id)"
        >
            <template #error="{ error }">
                <h1 class="sr-only">Объявление</h1>
                <div class="lead-empty" role="alert">
                    <h2>
                        {{ error.status === 404 ? 'Объявления нет' : 'Объявление не загрузилось' }}
                    </h2>
                    <p>{{ error.userMessage }}</p>
                    <p v-if="error.requestId" class="note">
                        Код обращения: <code>{{ error.requestId }}</code>
                    </p>
                    <button
                        v-if="error.isRetryable"
                        type="button"
                        class="btn"
                        @click="host.run(route.params.id)"
                    >
                        Повторить
                    </button>
                    <RouterLink v-else class="btn" :to="searchLink"
                        >Найти другого хозяина</RouterLink
                    >
                </div>
            </template>

            <div v-if="h" class="host-grid">
                <div>
                    <h1>{{ name }}, {{ h.district }} район</h1>
                    <p class="lede">{{ money(h.price_per_night) }} за ночь. {{ rating }}.</p>
                    <div class="who">
                        <div class="avatar" aria-hidden="true">{{ name.slice(0, 1) }}</div>
                        <div>
                            <b>{{ name }}</b><span class="verified">Проверен модератором</span>
                            <p>Берёт {{ places }}.</p>
                        </div>
                    </div>
                    <p v-if="h.about" class="about">{{ h.about }}</p>
                    <p v-else class="about">Хозяин пока ничего о себе не написал.</p>
                </div>
                <BookingForm
                    :host="h"
                    :check-in="q('check_in')"
                    :check-out="q('check_out')"
                    :pet-id="q('pet')"
                    @sent="sent"
                />
            </div>
        </AsyncBoundary>
    </main>
</template>
