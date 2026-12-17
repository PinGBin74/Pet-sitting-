<script setup>
// Confirmation of a cancellation. A native modal dialog: focus stays inside,
// Escape closes it, and focus returns to the button that opened it.
import { computed, nextTick, ref, watch } from 'vue';
import { cancelBooking } from '@/api/bookings.js';
import { formatRange } from '@/utils/dates.js';

const props = defineProps({
    /** @type {import('@/api/bookings.js').Booking | null} */
    booking: { type: Object, default: null },
    /** The button that opened the dialog: focus goes back to it */
    opener: { type: Object, default: null },
});
const emit = defineEmits(['close', 'cancelled']);

const dialog = ref(null);
const sending = ref(false);
const error = ref(null);

const isRequest = computed(() => props.booking?.status === 'requested');
const what = computed(() => (isRequest.value ? 'просьбу' : 'бронь'));

watch(
    () => props.booking,
    async (booking) => {
        error.value = null;
        await nextTick();
        if (booking && !dialog.value?.open) dialog.value?.showModal?.();
    },
);

function close() {
    if (dialog.value?.open) dialog.value.close();
    emit('close');
    props.opener?.focus?.();
}

async function confirm() {
    sending.value = true;
    error.value = null;
    try {
        const updated = await cancelBooking(props.booking.id);
        emit('cancelled', updated);
        close();
    } catch (caught) {
        error.value = caught;
    } finally {
        sending.value = false;
    }
}
</script>

<template>
    <dialog
        ref="dialog"
        class="dialog"
        aria-labelledby="cancel-title"
        aria-describedby="cancel-text"
        @cancel.prevent="close"
    >
        <template v-if="booking">
            <h2 id="cancel-title">
                Отменить {{ what }} на {{ formatRange(booking.check_in, booking.check_out) }}?
            </h2>
            <p id="cancel-text">
                Хозяин получит письмо об отмене. Вернуть {{ what }} нельзя: придётся отправить новую
                просьбу, а место могут занять.
            </p>
            <div v-if="error" class="summary" role="alert">
                <p>{{ error.userMessage }}</p>
                <p v-if="error.requestId" class="note">
                    Код обращения: <code>{{ error.requestId }}</code>
                </p>
            </div>
            <div class="row">
                <button type="button" class="btn quiet" @click="close">Не отменять</button>
                <button type="button" class="btn danger" :disabled="sending" @click="confirm">
                    {{ sending ? 'Отменяем…' : `Отменить ${what}` }}
                </button>
            </div>
        </template>
    </dialog>
</template>
