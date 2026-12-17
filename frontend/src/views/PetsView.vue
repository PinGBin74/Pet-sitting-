<script setup>
import { computed, nextTick, reactive, ref } from 'vue';
import { useRoute } from 'vue-router';
import { ApiError } from '@/api/errors.js';
import { createPet, listPets } from '@/api/pets.js';
import { useAsyncState } from '@/composables/useAsyncState.js';
import AsyncBoundary from '@/components/AsyncBoundary.vue';
import { formatDay, isIsoDate, todayLocal } from '@/utils/dates.js';
import { number, plural, speciesName } from '@/utils/format.js';
import { safeNext } from '@/utils/redirect.js';

const route = useRoute();
const pets = useAsyncState(listPets);
pets.run();
const added = ref([]);
const items = computed(() => [...(pets.data.value?.items ?? []), ...added.value]);
const back = computed(() => (route.query.next ? safeNext(route.query.next) : null));

const today = todayLocal();
const blank = () => ({ species: '', breed: '', weight: '', vaccinatedOn: '', notes: '' });
const form = reactive(blank());
const errors = ref({});
const general = ref(null);
const sending = ref(false);
const created = ref(null);
const summary = ref(null);

const FIELD_IDS = {
    species: 'pet-species-0',
    breed: 'pet-breed',
    weight_kg: 'pet-weight',
    vaccinated_on: 'pet-vaccinated',
    notes: 'pet-notes',
};

function weightValue() {
    return Number(String(form.weight).replace(',', '.').trim());
}

function validate() {
    const found = {};
    if (!form.species) found.species = 'Выберите, кошка это или собака';
    if (!form.breed.trim())
        found.breed = 'Укажите породу. Если её нет — так и напишите: «без породы»';
    const weight = weightValue();
    if (!form.weight || !Number.isFinite(weight) || weight <= 0 || weight > 120) {
        found.weight_kg = 'Укажите вес в килограммах, например 4,2';
    }
    if (!isIsoDate(form.vaccinatedOn)) found.vaccinated_on = 'Укажите дату последней прививки';
    else if (form.vaccinatedOn > todayLocal())
        found.vaccinated_on = 'Дата прививки не может быть в будущем';
    return found;
}

async function submit() {
    if (sending.value) return;
    general.value = null;
    created.value = null;
    errors.value = validate();
    if (!Object.keys(errors.value).length) {
        sending.value = true;
        try {
            const pet = await createPet({
                species: form.species,
                breed: form.breed.trim(),
                weight_kg: weightValue(),
                vaccinated_on: form.vaccinatedOn,
                ...(form.notes.trim() ? { notes: form.notes.trim() } : {}),
            });
            added.value = [...added.value, pet];
            created.value = pet;
            Object.assign(form, blank());
            return;
        } catch (error) {
            if (error instanceof ApiError && error.status === 422 && error.fieldErrors.length) {
                const byField = {};
                for (const { field } of error.fieldErrors) {
                    if (FIELD_IDS[field]) byField[field] = 'Проверьте это поле';
                }
                errors.value = byField;
                if (!Object.keys(byField).length) general.value = error;
            } else {
                general.value = error;
            }
        } finally {
            sending.value = false;
        }
    }
    await nextTick();
    summary.value?.focus();
}

const summaryItems = computed(() =>
    Object.entries(errors.value).map(([field, message]) => ({ id: FIELD_IDS[field], message })),
);
const errorCount = computed(() => summaryItems.value.length + (general.value ? 1 : 0));
const describedBy = (field) => (errors.value[field] ? `${FIELD_IDS[field]}-err` : undefined);
</script>

<template>
    <main id="main" class="page" tabindex="-1">
        <div class="list-head"><h1>Питомцы</h1></div>
        <p class="lede">Хозяин увидит карточку, когда вы попросите приютить питомца.</p>

        <div v-if="created" class="toast" role="status">
            <b>Карточка заведена.</b>
            <span>
                {{ created.breed }} теперь в списке.
                <RouterLink v-if="back" class="text-link" :to="back"
                    >Вернуться к просьбе</RouterLink
                >
            </span>
        </div>

        <div class="split">
            <AsyncBoundary
                :is-loading="pets.isLoading.value"
                :error="pets.error.value"
                :is-empty="items.length === 0"
                loading-text="Загружаем карточки питомцев"
                error-title="Карточки не загрузились"
                @retry="pets.run()"
            >
                <template #empty>
                    <div class="lead-empty">
                        <h2>Карточек пока нет</h2>
                        <p>
                            Заполните форму: порода, вес и дата прививки. Без карточки нельзя
                            попросить приютить.
                        </p>
                        <a class="btn" href="#pet-species-0">Заполнить карточку</a>
                    </div>
                </template>
                <section aria-labelledby="pets-list">
                    <h2 id="pets-list" class="h2">
                        {{ items.length }}
                        {{ plural(items.length, ['карточка', 'карточки', 'карточек']) }}
                    </h2>
                    <ul class="pet-list">
                        <li v-for="pet in items" :key="pet.id">
                            <b>{{ pet.breed }}</b>
                            <span
                                >{{ speciesName(pet.species) }}, {{ number(pet.weight_kg) }} кг,
                                прививка {{ formatDay(pet.vaccinated_on) }}</span
                            >
                            <span v-if="pet.notes">{{ pet.notes }}</span>
                        </li>
                    </ul>
                </section>
            </AsyncBoundary>

            <form class="request" aria-labelledby="pet-form" novalidate @submit.prevent="submit">
                <h2 id="pet-form">Новая карточка</h2>
                <div v-if="errorCount" ref="summary" class="summary" role="alert" tabindex="-1">
                    <h3>
                        Карточка не сохранена: {{ errorCount }}
                        {{ plural(errorCount, ['ошибка', 'ошибки', 'ошибок']) }}
                    </h3>
                    <ul>
                        <li v-for="item in summaryItems" :key="item.id">
                            <a :href="`#${item.id}`">{{ item.message }}</a>
                        </li>
                        <li v-if="general">
                            {{ general.userMessage }}
                            <template v-if="general.requestId">
                                Код обращения: <code>{{ general.requestId }}</code>
                            </template>
                        </li>
                    </ul>
                </div>

                <fieldset :aria-describedby="describedBy('species')">
                    <legend>Кто это</legend>
                    <div class="choice" :class="{ invalid: errors.species }">
                        <label class="pet"
                            ><input
                                id="pet-species-0"
                                v-model="form.species"
                                type="radio"
                                value="cat"
                            /><b>Кошка</b></label
                        >
                        <label class="pet"
                            ><input v-model="form.species" type="radio" value="dog" /><b
                                >Собака</b
                            ></label
                        >
                    </div>
                    <p v-if="errors.species" id="pet-species-0-err" class="err">
                        {{ errors.species }}
                    </p>
                </fieldset>
                <div class="field">
                    <label for="pet-breed">Порода</label>
                    <input
                        id="pet-breed"
                        v-model="form.breed"
                        class="input"
                        maxlength="100"
                        autocomplete="off"
                        :aria-invalid="errors.breed ? 'true' : undefined"
                        :aria-describedby="describedBy('breed')"
                    />
                    <p v-if="errors.breed" id="pet-breed-err" class="err">{{ errors.breed }}</p>
                </div>
                <div class="pair">
                    <div class="field">
                        <label for="pet-weight">Вес, кг</label>
                        <input
                            id="pet-weight"
                            v-model="form.weight"
                            class="input"
                            inputmode="decimal"
                            autocomplete="off"
                            :aria-invalid="errors.weight_kg ? 'true' : undefined"
                            :aria-describedby="describedBy('weight_kg')"
                        />
                    </div>
                    <div class="field">
                        <label for="pet-vaccinated">Последняя прививка</label>
                        <input
                            id="pet-vaccinated"
                            v-model="form.vaccinatedOn"
                            class="input"
                            type="date"
                            :max="today"
                            :aria-invalid="errors.vaccinated_on ? 'true' : undefined"
                            :aria-describedby="describedBy('vaccinated_on')"
                        />
                    </div>
                </div>
                <p v-if="errors.weight_kg" id="pet-weight-err" class="err">
                    {{ errors.weight_kg }}
                </p>
                <p v-if="errors.vaccinated_on" id="pet-vaccinated-err" class="err">
                    {{ errors.vaccinated_on }}
                </p>
                <div class="field">
                    <label for="pet-notes">Что важно знать хозяину</label>
                    <textarea
                        id="pet-notes"
                        v-model="form.notes"
                        class="input"
                        maxlength="2000"
                        aria-describedby="pet-notes-hint"
                    ></textarea>
                    <span id="pet-notes-hint" class="hint"
                        >Необязательно: корм, привычки, чего боится</span
                    >
                </div>
                <button class="btn" type="submit" :disabled="sending">
                    {{ sending ? 'Сохраняем…' : 'Сохранить карточку' }}
                </button>
            </form>
        </div>
    </main>
</template>
