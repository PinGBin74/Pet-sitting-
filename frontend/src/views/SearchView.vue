<script setup>
// The search is a sentence with blanks to fill, and the hosts are notices on
// the wall of a stairwell. The search lives in the address: back from a host
// returns to the same dates and district.
import { computed, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { searchHosts } from '@/api/hosts.js';
import { listPets } from '@/api/pets.js';
import { useAsyncState } from '@/composables/useAsyncState.js';
import { useAuthStore } from '@/stores/auth.js';
import AsyncBoundary from '@/components/AsyncBoundary.vue';
import ErrorSheet from '@/components/ErrorSheet.vue';
import HostNotice from '@/components/HostNotice.vue';
import NoticeSkeleton from '@/components/NoticeSkeleton.vue';
import { addDays, formatDay, isIsoDate, nightsBetween, todayLocal } from '@/utils/dates.js';
import { DISTRICTS, inDistrict } from '@/utils/districts.js';
import { plural } from '@/utils/format.js';

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();

/** The search from the address, with defaults and impossible dates fixed */
const search = computed(() => {
    const today = todayLocal();
    const q = route.query;
    let checkIn = isIsoDate(q.check_in) && q.check_in >= today ? q.check_in : addDays(today, 7);
    let checkOut =
        isIsoDate(q.check_out) && q.check_out > checkIn ? q.check_out : addDays(checkIn, 3);
    const district = typeof q.district === 'string' && q.district ? q.district : DISTRICTS[0];
    const pet = typeof q.pet === 'string' ? q.pet : undefined;
    return { checkIn, checkOut, district, pet };
});

function update(change) {
    const next = { ...search.value, ...change };
    if (next.checkOut <= next.checkIn) next.checkOut = addDays(next.checkIn, 1);
    router.replace({
        query: {
            district: next.district,
            check_in: next.checkIn,
            check_out: next.checkOut,
            ...(next.pet ? { pet: next.pet } : {}),
        },
    });
}

const nights = computed(() => nightsBetween(search.value.checkIn, search.value.checkOut));

// Pets: only to say whom the search is for and to carry the choice to the request
const pets = useAsyncState(listPets);
watch(
    () => auth.isAuthenticated,
    (signedIn) => signedIn && pets.run(),
    { immediate: true },
);
const petItems = computed(() => (auth.isAuthenticated ? (pets.data.value?.items ?? []) : []));
const selectedPet = computed(
    () => petItems.value.find((p) => p.id === search.value.pet) ?? petItems.value[0],
);

// Date blanks open a small panel under the sentence
const editing = ref(null); // 'in' | 'out' | null
const draft = ref('');
const slotIn = ref(null);
const slotOut = ref(null);
const dateInput = ref(null);

function openDate(which) {
    editing.value = which;
    draft.value = which === 'in' ? search.value.checkIn : search.value.checkOut;
    setTimeout(() => dateInput.value?.focus());
}
function closeDate() {
    const which = editing.value;
    editing.value = null;
    (which === 'in' ? slotIn : slotOut).value?.focus();
}
function applyDate() {
    if (isIsoDate(draft.value)) {
        update(editing.value === 'in' ? { checkIn: draft.value } : { checkOut: draft.value });
    }
    closeDate();
}
const minDraft = computed(() =>
    editing.value === 'out' ? addDays(search.value.checkIn, 1) : todayLocal(),
);

// The wall: the first page through the async state, more pages appended
const hosts = useAsyncState((s) =>
    searchHosts({ district: s.district, checkIn: s.checkIn, checkOut: s.checkOut }),
);
const extra = ref([]);
const nextCursor = ref(null);
const moreError = ref(null);
const loadingMore = ref(false);

watch(
    () => [search.value.district, search.value.checkIn, search.value.checkOut],
    () => hosts.run(search.value),
    { immediate: true },
);
watch(hosts.data, (page) => {
    extra.value = [];
    nextCursor.value = page?.next_cursor ?? null;
});

const items = computed(() => [...(hosts.data.value?.items ?? []), ...extra.value]);

async function loadMore() {
    loadingMore.value = true;
    moreError.value = null;
    try {
        const page = await searchHosts({ ...search.value, cursor: nextCursor.value });
        extra.value = [...extra.value, ...page.items];
        nextCursor.value = page.next_cursor;
    } catch (error) {
        moreError.value = error;
    } finally {
        loadingMore.value = false;
    }
}

const notices = (n) => `${n} ${plural(n, ['объявление', 'объявления', 'объявлений'])}`;
const found = computed(() => {
    const forWhom = selectedPet.value ? ` для ${selectedPet.value.breed}` : '';
    const more = nextCursor.value ? ' и ещё есть' : '';
    return `${notices(items.value.length)}${forWhom} ${inDistrict(search.value.district)}${more}`;
});
const neighbour = computed(() => {
    const i = DISTRICTS.indexOf(search.value.district);
    return DISTRICTS[(i + 1) % DISTRICTS.length];
});
const noticeQuery = computed(() => ({
    check_in: search.value.checkIn,
    check_out: search.value.checkOut,
    ...(selectedPet.value ? { pet: selectedPet.value.id } : {}),
}));
</script>

<template>
    <main id="main" tabindex="-1">
        <div class="ask">
            <h1>
                Ищу, у кого оставить
                <select
                    v-if="petItems.length"
                    class="slot"
                    aria-label="Кого оставляете"
                    :value="selectedPet?.id"
                    @change="update({ pet: $event.target.value })"
                >
                    <option v-for="pet in petItems" :key="pet.id" :value="pet.id">
                        {{ pet.breed }}
                    </option>
                </select>
                <template v-else>питомца</template>
                с&nbsp;<button
                    ref="slotIn"
                    type="button"
                    class="slot"
                    aria-haspopup="dialog"
                    :aria-expanded="editing === 'in'"
                    :aria-label="`Дата заезда: ${formatDay(search.checkIn)}. Изменить`"
                    @click="openDate('in')"
                >
                    {{ formatDay(search.checkIn) }}
                </button>
                по&nbsp;<button
                    ref="slotOut"
                    type="button"
                    class="slot"
                    aria-haspopup="dialog"
                    :aria-expanded="editing === 'out'"
                    :aria-label="`Дата выезда: ${formatDay(search.checkOut)}. Изменить`"
                    @click="openDate('out')"
                >
                    {{ formatDay(search.checkOut) }}
                </button>
                в&nbsp;районе
                <select
                    class="slot"
                    aria-label="Район"
                    :value="search.district"
                    @change="update({ district: $event.target.value })"
                >
                    <option v-for="d in DISTRICTS" :key="d" :value="d">{{ d }}</option>
                </select>
            </h1>
            <div
                v-if="editing"
                class="popover-anchor"
                role="dialog"
                :aria-label="editing === 'in' ? 'Дата заезда' : 'Дата выезда'"
                @keydown.esc.stop="closeDate"
            >
                <form class="popover" @submit.prevent="applyDate">
                    <label for="date-draft">{{
                        editing === 'in' ? 'Дата заезда' : 'Дата выезда'
                    }}</label>
                    <input
                        id="date-draft"
                        ref="dateInput"
                        v-model="draft"
                        class="input"
                        type="date"
                        :min="minDraft"
                        required
                    />
                    <button class="btn" type="submit">Готово</button>
                </form>
            </div>
            <p>
                {{ nights }} {{ plural(nights, ['ночь', 'ночи', 'ночей']) }}. Показываем хозяев,
                которых проверил модератор и у которых есть место на все эти даты.
            </p>
        </div>

        <div class="wall">
            <AsyncBoundary
                :is-loading="hosts.isLoading.value"
                :error="hosts.error.value"
                :is-empty="items.length === 0"
                loading-text="Загружаем объявления"
                @retry="hosts.run(search)"
            >
                <template #loading>
                    <div class="board">
                        <NoticeSkeleton tilt="-1deg" />
                        <NoticeSkeleton tilt=".8deg" />
                        <NoticeSkeleton tilt="-.4deg" />
                    </div>
                </template>

                <template #error="{ error }">
                    <div class="wall-sheet">
                        <ErrorSheet
                            :error="error"
                            title="Объявления сейчас не загрузились"
                            @retry="hosts.run(search)"
                        />
                    </div>
                </template>

                <template #empty>
                    <div class="wall-sheet">
                        <div class="sheet" role="status">
                            <h2 class="notice-title">
                                На эти даты {{ inDistrict(search.district) }} свободных хозяев нет
                            </h2>
                            <p>
                                Все заняты с {{ formatDay(search.checkIn) }} по
                                {{ formatDay(search.checkOut) }}. Попробуйте соседний район или
                                другие даты.
                            </p>
                            <button
                                type="button"
                                class="btn"
                                @click="update({ district: neighbour })"
                            >
                                Искать {{ inDistrict(neighbour) }}
                            </button>
                        </div>
                    </div>
                </template>

                <div class="wall-head">
                    <h2>{{ found }}</h2>
                </div>
                <p class="sr-only" role="status">Найдено: {{ found }}.</p>
                <div class="board">
                    <HostNotice
                        v-for="(host, i) in items"
                        :key="host.id"
                        :host="host"
                        :index="i"
                        :query="noticeQuery"
                    />
                </div>
                <div v-if="moreError" class="wall-sheet">
                    <ErrorSheet
                        :error="moreError"
                        title="Следующие объявления не загрузились"
                        @retry="loadMore"
                    />
                </div>
                <button
                    v-else-if="nextCursor"
                    type="button"
                    class="more"
                    :disabled="loadingMore"
                    @click="loadMore"
                >
                    {{ loadingMore ? 'Загружаем…' : 'Показать ещё объявления' }}
                </button>
            </AsyncBoundary>
        </div>
    </main>
</template>
