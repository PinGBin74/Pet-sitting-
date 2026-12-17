<script setup>
import { computed } from 'vue';
import { ContractError } from '@/api/errors.js';

const props = defineProps({
    error: { type: Object, required: true },
    title: { type: String, default: 'Не получилось' },
});
defineEmits(['retry']);

const isContract = computed(() => props.error instanceof ContractError);
const heading = computed(() =>
    isContract.value ? 'Сервер ответил не так, как договаривались' : props.title,
);
const message = computed(
    () => props.error.userMessage ?? 'Что-то пошло не так. Обновите страницу.',
);
</script>

<template>
    <div class="sheet err-sheet" role="alert">
        <h3>{{ heading }}</h3>
        <p>{{ message }}</p>
        <p v-if="error.requestId" class="request-id">
            Если напишете в поддержку, назовите код обращения: <code>{{ error.requestId }}</code>
        </p>
        <button v-if="error.isRetryable" type="button" class="btn" @click="$emit('retry')">
            Повторить
        </button>
        <p v-if="isContract" class="tech">
            Для разработчиков: в ответе <code>{{ error.operation }}</code> {{ error.technical }}.
        </p>
    </div>
</template>
