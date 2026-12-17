<script setup>
// Four states of a screen in one place: loading, failure, empty, data.
// Empty and failure look alike when both are blank; here they cannot.
import ErrorSheet from './ErrorSheet.vue';

defineProps({
    isLoading: Boolean,
    error: { type: Object, default: null },
    isEmpty: Boolean,
    loadingText: { type: String, default: 'Загружаем…' },
    errorTitle: { type: String, default: 'Не загрузилось' },
});
defineEmits(['retry']);
</script>

<template>
    <div v-if="isLoading" aria-busy="true">
        <p class="sr-only" role="status">{{ loadingText }}</p>
        <slot name="loading">
            <p class="loading-line" aria-hidden="true">{{ loadingText }}</p>
        </slot>
    </div>

    <slot v-else-if="error" name="error" :error="error">
        <ErrorSheet :error="error" :title="errorTitle" @retry="$emit('retry')" />
    </slot>

    <slot v-else-if="isEmpty" name="empty" />

    <slot v-else />
</template>
