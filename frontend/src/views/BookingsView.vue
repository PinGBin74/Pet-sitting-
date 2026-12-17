<script setup>
import { computed, nextTick, ref, shallowRef } from 'vue';
import { useRoute } from 'vue-router';
import { listMyBookings } from '@/api/bookings.js';
import { useAsyncState } from '@/composables/useAsyncState.js';
import AsyncBoundary from '@/components/AsyncBoundary.vue';
import CancelDialog from '@/components/CancelDialog.vue';
import { describeBooking, FILTERS } from '@/utils/bookingStatus.js';
import { formatMoment, formatRange, nightsBetween } from '@/utils/dates.js';
import { money, plural, speciesName } from '@/utils/format.js';

const route = useRoute();
const bookings = useAsyncState(listMyBookings);
bookings.run();

// Cancelled bookings replace their old version in place
const replaced = ref({});
const items = computed(() =>
    (bookings.data.value?.items ?? []).map((b) => replaced.value[b.id] ?? b),
);
const shown = computed(() =>
    items.value.map((booking) => ({ booking, view: describeBooking(booking) })),
);

const filter = computed(() =>
    FILTERS.some((f) => f.id === route.query.show) ? route.query.show : 'all',
);
const counts = computed(() => {
    const result = { all: shown.value.length };
    for (const { view } of shown.value) result[view.group] = (result[view.group] ?? 0) + 1;
    return result;
});
const visible = computed(() =>
    filter.value === 'all' ? shown.value : shown.value.filter((s) => s.view.group === filter.value),
);

// Only while it still waits: after a cancellation «sent» would mislead
const sent = computed(() =>
    items.value.find((b) => b.id === route.query.sent && b.status === 'requested'),
);

const nights = (b) => nightsBetween(b.check_in, b.check_out);
const stay = (b) => {
    const n = nights(b);
    const total = b.host ? `, ${money(n * b.host.price_per_night)}` : '';
    return `${n} ${plural(n, ['ночь', 'ночи', 'ночей'])}${total}`;
};
const hostLine = (b) =>
    b.host
        ? `${b.host.display_name}, ${b.host.district} район, ${money(b.host.price_per_night)} за ночь`
        : `${speciesName(b.pet.species)}, ${String(b.pet.weight_kg).replace('.', ',')} кг`;

const cancelling = shallowRef(null);
const opener = shallowRef(null);
const announcement = ref('');

function askCancel(booking, event) {
    opener.value = event.currentTarget;
    cancelling.value = booking;
}
async function cancelled(updated) {
    replaced.value = { ...replaced.value, [updated.id]: updated };
    announcement.value = updated.status === 'cancelled' ? 'Отменено.' : '';
    // The button that opened the dialog is gone: focus the booking itself
    await nextTick();
    document.getElementById(`booking-${updated.id}`)?.focus();
}
</script>

<template>
    <main id="main" class="page" tabindex="-1">
        <div class="list-head">
            <h1>Мои брони</h1>
            <nav v-if="items.length" class="filters" aria-label="Какие брони показать">
                <RouterLink
                    v-for="f in FILTERS"
                    :key="f.id"
                    v-slot="{ href, navigate }"
                    :to="{ query: f.id === 'all' ? {} : { show: f.id } }"
                    custom
                >
                    <a
                        :href="href"
                        :aria-current="filter === f.id ? 'page' : undefined"
                        @click="navigate"
                        >{{ f.label }} {{ counts[f.id] ?? 0 }}</a
                    >
                </RouterLink>
            </nav>
        </div>

        <div v-if="sent" class="toast" role="status">
            <b>Просьба отправлена.</b>
            <span>Хозяин ответит до {{ formatMoment(sent.expires_at) }}.</span>
        </div>
        <p class="sr-only" role="status">{{ announcement }}</p>

        <AsyncBoundary
            :is-loading="bookings.isLoading.value"
            :error="bookings.error.value"
            :is-empty="items.length === 0"
            loading-text="Загружаем брони"
            error-title="Брони сейчас не загрузились"
            @retry="bookings.run()"
        >
            <template #empty>
                <div class="lead-empty">
                    <h2>Броней пока нет</h2>
                    <p>Найдите хозяина рядом и попросите приютить питомца.</p>
                    <RouterLink class="btn" :to="{ name: 'search' }">Найти передержку</RouterLink>
                </div>
            </template>

            <div v-if="visible.length === 0" class="lead-empty">
                <h2>Здесь пусто</h2>
                <p>В этом разделе броней нет.</p>
                <RouterLink class="btn quiet" :to="{ query: {} }">Показать все брони</RouterLink>
            </div>

            <article
                v-for="{ booking, view } in visible"
                :id="`booking-${booking.id}`"
                :key="booking.id"
                class="booking"
                tabindex="-1"
                :aria-labelledby="`b-${booking.id}`"
            >
                <div class="dates">
                    {{ formatRange(booking.check_in, booking.check_out)
                    }}<small>{{ stay(booking) }}</small>
                </div>
                <div class="what">
                    <h2 :id="`b-${booking.id}`">{{ booking.pet.breed }}</h2>
                    <p>{{ hostLine(booking) }}</p>
                    <p v-if="booking.counterpart_contact" class="contact">
                        Связаться: {{ booking.counterpart_contact.display_name }},
                        <a :href="`mailto:${booking.counterpart_contact.email}`">{{
                            booking.counterpart_contact.email
                        }}</a>
                    </p>
                </div>
                <div class="state-side">
                    <div v-if="view.tone === 'unknown'" class="unknown-status">
                        {{ view.label }}
                    </div>
                    <div v-else class="status" :class="view.tone">{{ view.label }}</div>
                    <p v-if="view.line">{{ view.line }}</p>
                    <button
                        v-if="view.cancel"
                        type="button"
                        class="link-btn"
                        aria-haspopup="dialog"
                        @click="askCancel(booking, $event)"
                    >
                        {{ view.cancel }}
                    </button>
                </div>
            </article>
        </AsyncBoundary>

        <CancelDialog
            :booking="cancelling"
            :opener="opener"
            @close="cancelling = null"
            @cancelled="cancelled"
        />
    </main>
</template>
