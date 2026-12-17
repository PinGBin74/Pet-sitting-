<script setup>
// The request to a host. One Idempotency-Key per intent: a double click or a
// retry after a lost answer gives one booking. The button is locked while
// the request is on its way.
import { computed, nextTick, reactive, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import { createBooking } from '@/api/bookings.js';
import { ApiError } from '@/api/errors.js';
import { listPets } from '@/api/pets.js';
import { useAsyncState } from '@/composables/useAsyncState.js';
import { useAuthStore } from '@/stores/auth.js';
import { addDays, formatDay, isIsoDate, nightsBetween, todayLocal } from '@/utils/dates.js';
import { money, number, plural, speciesName } from '@/utils/format.js';
import { useIdempotencyKey } from '@/utils/idempotency.js';
import AsyncBoundary from './AsyncBoundary.vue';

const props = defineProps({
    /** @type {import('@/api/hosts.js').HostPublic} */
    host: { type: Object, required: true },
    checkIn: { type: String, default: '' },
    checkOut: { type: String, default: '' },
    petId: { type: String, default: '' },
});
const emit = defineEmits(['sent']);

const auth = useAuthStore();
const route = useRoute();
const pets = useAsyncState(listPets);
watch(
    () => auth.isAuthenticated,
    (signedIn) => signedIn && pets.run(),
    { immediate: true },
);
const petItems = computed(() => pets.data.value?.items ?? []);

const today = todayLocal();
const form = reactive({
    checkIn: isIsoDate(props.checkIn) && props.checkIn >= today ? props.checkIn : addDays(today, 7),
    checkOut: '',
    petId: props.petId,
});
form.checkOut =
    isIsoDate(props.checkOut) && props.checkOut > form.checkIn
        ? props.checkOut
        : addDays(form.checkIn, 3);
watch(petItems, (items) => {
    if (!items.some((p) => p.id === form.petId)) form.petId = items.length === 1 ? items[0].id : '';
});

const errors = ref({}); // field → message
const general = ref(null); // ApiError or message shown in the summary
const sending = ref(false);
const summary = ref(null);
const keyFor = useIdempotencyKey();

const nights = computed(() =>
    isIsoDate(form.checkIn) && isIsoDate(form.checkOut)
        ? nightsBetween(form.checkIn, form.checkOut)
        : 0,
);

const FIELD_IDS = { check_in: 'req-in', check_out: 'req-out', pet_id: 'req-pet-0' };
const SERVER_FIELD_MESSAGES = {
    check_in: 'Проверьте дату заезда',
    check_out: 'Проверьте дату выезда',
    pet_id: 'Выберите, кого оставляете',
    host_id: 'Объявление устарело. Вернитесь к поиску',
};

function validate() {
    const found = {};
    if (!isIsoDate(form.checkIn)) found.check_in = 'Укажите дату заезда';
    else if (form.checkIn < todayLocal()) found.check_in = 'Заезд не может быть в прошлом';
    if (!isIsoDate(form.checkOut)) found.check_out = 'Укажите дату выезда';
    else if (isIsoDate(form.checkIn) && form.checkOut <= form.checkIn) {
        found.check_out = 'Выезд должен быть позже заезда хотя бы на одну ночь';
    }
    if (!form.petId) found.pet_id = 'Выберите, кого оставляете';
    return found;
}

async function showSummary() {
    await nextTick();
    summary.value?.focus();
}

async function submit() {
    if (sending.value) return;
    general.value = null;
    errors.value = validate();
    if (Object.keys(errors.value).length) return showSummary();

    const booking = {
        hostId: props.host.id,
        petId: form.petId,
        checkIn: form.checkIn,
        checkOut: form.checkOut,
    };
    sending.value = true;
    try {
        emit('sent', await createBooking(booking, keyFor(booking)));
    } catch (error) {
        if (error instanceof ApiError && error.status === 422 && error.fieldErrors.length) {
            const byField = {};
            for (const { field } of error.fieldErrors) {
                if (SERVER_FIELD_MESSAGES[field]) byField[field] = SERVER_FIELD_MESSAGES[field];
            }
            errors.value = byField;
            // A rule of the whole request (dates in the past, too short a stay) has no field
            if (!Object.keys(byField).length) {
                general.value = 'Проверьте даты: заезд не в прошлом, выезд хотя бы на ночь позже.';
            }
        } else {
            general.value = error;
        }
        showSummary();
    } finally {
        sending.value = false;
    }
}

const summaryItems = computed(() =>
    Object.entries(errors.value).map(([field, message]) => ({ id: FIELD_IDS[field], message })),
);
const errorCount = computed(() => summaryItems.value.length + (general.value ? 1 : 0));
const generalText = computed(() =>
    typeof general.value === 'string' ? general.value : general.value?.userMessage,
);
</script>

<template>
    <section class="request" aria-labelledby="req-title">
        <h2 id="req-title">Попросить приютить</h2>

        <div v-if="!auth.isAuthenticated">
            <p>Чтобы попросить приютить питомца, войдите. Даты и объявление сохранятся.</p>
            <RouterLink class="btn" :to="{ name: 'login', query: { next: route.fullPath } }">
                Войти
            </RouterLink>
            <p class="note">
                Нет учётной записи?
                <RouterLink :to="{ name: 'register', query: { next: route.fullPath } }">
                    Зарегистрироваться
                </RouterLink>
            </p>
        </div>

        <AsyncBoundary
            v-else
            :is-loading="pets.isLoading.value"
            :error="pets.error.value"
            :is-empty="petItems.length === 0"
            loading-text="Загружаем ваших питомцев"
            error-title="Питомцы не загрузились"
            @retry="pets.run()"
        >
            <template #empty>
                <p>Сначала заведите карточку питомца: хозяин увидит породу, вес и дату прививки.</p>
                <RouterLink class="btn" :to="{ name: 'pets', query: { next: route.fullPath } }">
                    Завести карточку питомца
                </RouterLink>
            </template>

            <form novalidate @submit.prevent="submit">
                <div v-if="errorCount" ref="summary" class="summary" role="alert" tabindex="-1">
                    <h3>
                        Просьба не отправлена: {{ errorCount }}
                        {{ plural(errorCount, ['ошибка', 'ошибки', 'ошибок']) }}
                    </h3>
                    <ul>
                        <li v-for="item in summaryItems" :key="item.id">
                            <a :href="`#${item.id}`">{{ item.message }}</a>
                        </li>
                        <li v-if="generalText">
                            {{ generalText }}
                            <template v-if="general?.requestId">
                                Код обращения: <code>{{ general.requestId }}</code>
                            </template>
                        </li>
                    </ul>
                </div>

                <fieldset>
                    <legend>Даты</legend>
                    <div class="pair">
                        <div>
                            <label for="req-in">Заезд</label>
                            <input
                                id="req-in"
                                v-model="form.checkIn"
                                class="input"
                                type="date"
                                :min="today"
                                :aria-invalid="errors.check_in ? 'true' : undefined"
                                :aria-describedby="errors.check_in ? 'req-in-err' : undefined"
                            />
                        </div>
                        <div>
                            <label for="req-out">Выезд</label>
                            <input
                                id="req-out"
                                v-model="form.checkOut"
                                class="input"
                                type="date"
                                :min="today"
                                :aria-invalid="errors.check_out ? 'true' : undefined"
                                :aria-describedby="errors.check_out ? 'req-out-err' : undefined"
                            />
                        </div>
                    </div>
                    <p v-if="errors.check_in" id="req-in-err" class="err">{{ errors.check_in }}</p>
                    <p v-if="errors.check_out" id="req-out-err" class="err">
                        {{ errors.check_out }}
                    </p>
                </fieldset>

                <fieldset :aria-describedby="errors.pet_id ? 'req-pet-err' : undefined">
                    <legend>Кого оставляете</legend>
                    <div class="pets" :class="{ invalid: errors.pet_id }">
                        <label v-for="(pet, i) in petItems" :key="pet.id" class="pet">
                            <input
                                :id="`req-pet-${i}`"
                                v-model="form.petId"
                                type="radio"
                                :value="pet.id"
                            />
                            <div>
                                <b>{{ pet.breed }}</b><br />
                                <span
                                    >{{ speciesName(pet.species) }}, {{ number(pet.weight_kg) }} кг,
                                    прививка {{ formatDay(pet.vaccinated_on) }}</span
                                >
                            </div>
                        </label>
                    </div>
                    <p v-if="errors.pet_id" id="req-pet-err" class="err">{{ errors.pet_id }}</p>
                </fieldset>

                <div v-if="nights > 0" class="sum">
                    <span
                        >{{ nights }} {{ plural(nights, ['ночь', 'ночи', 'ночей']) }} ×
                        {{ money(host.price_per_night) }}</span
                    >
                    <b>{{ money(nights * host.price_per_night) }}</b>
                </div>
                <button class="btn" type="submit" :disabled="sending">
                    {{ sending ? 'Отправляем…' : 'Отправить просьбу' }}
                </button>
                <p class="note">
                    Хозяин ответит в течение 48 часов. Если не ответит, просьба отменится сама, и
                    можно попросить другого. Контакты друг друга вы увидите после подтверждения.
                </p>
            </form>
        </AsyncBoundary>
    </section>
</template>
