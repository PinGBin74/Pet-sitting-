<script setup>
// One host as a notice on the wall. The tear-off tabs are the places:
// as many tabs as the host takes pets, the taken ones torn off.
import { computed } from 'vue';
import { money, number, plural } from '@/utils/format.js';

const props = defineProps({
    /** @type {import('@/api/hosts.js').HostPublic} */
    host: { type: Object, required: true },
    /** Query of the search, carried to the host page: dates and pet */
    query: { type: Object, default: () => ({}) },
    index: { type: Number, default: 0 },
});

const TILTS = ['-1.1deg', '.9deg', '-.4deg', '1.3deg', '.6deg', '-.8deg'];
const TAPES = ['-3deg', '4deg', '-6deg', '2deg', '-2deg', '5deg'];
const MAX_TABS = 4;

const titleId = computed(() => `notice-${props.host.id}`);
const priceId = computed(() => `price-${props.host.id}`);
const title = computed(() => props.host.display_name ?? 'Хозяин без имени');
const style = computed(() => ({
    '--tilt': TILTS[props.index % TILTS.length],
    '--tape': TAPES[props.index % TAPES.length],
}));
const knowsFree = computed(() => typeof props.host.free_places === 'number');
const tabs = computed(() => {
    const count = Math.min(props.host.capacity, MAX_TABS);
    const taken = knowsFree.value
        ? Math.min(count, Math.max(0, props.host.capacity - props.host.free_places))
        : 0;
    // Torn tabs spread among the intact ones, like a notice people tore at random
    return Array.from({ length: count }, (_, i) => (i * 7 + props.index) % count < taken);
});
const reviews = computed(
    () =>
        `${props.host.reviews_count} ${plural(props.host.reviews_count, ['отзыву', 'отзывам', 'отзывам'])}`,
);
</script>

<template>
    <article class="notice" :style="style" :aria-labelledby="titleId">
        <h3 :id="titleId">{{ title }}</h3>
        <div :id="priceId" class="price">
            <b>{{ money(host.price_per_night) }}</b> за ночь
        </div>
        <p v-if="host.about" class="hand">{{ host.about }}</p>
        <ul class="facts">
            <li v-if="host.rating !== null">
                Оценка <b>{{ number(host.rating) }}</b> по {{ reviews }}
            </li>
            <li v-else class="new">Отзывов пока нет</li>
            <li v-if="knowsFree">
                Свободно мест: <b>{{ host.free_places }}</b> из {{ host.capacity }}
            </li>
            <li v-else>Мест: {{ host.capacity }}</li>
        </ul>
        <RouterLink
            class="open"
            :to="{ name: 'host', params: { id: host.id }, query }"
            :aria-describedby="`${titleId} ${priceId}`"
        >
            Открыть объявление
        </RouterLink>
        <div class="tabs" aria-hidden="true">
            <template v-for="(torn, i) in tabs" :key="i">
                <span v-if="torn" class="torn"></span>
                <span v-else-if="host.capacity <= MAX_TABS">Попросить<br />место</span>
                <span v-else></span>
            </template>
        </div>
    </article>
</template>
