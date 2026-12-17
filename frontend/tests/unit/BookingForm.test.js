import { beforeEach, describe, expect, it, vi } from 'vitest';
import { flushPromises } from '@vue/test-utils';
import BookingForm from '@/components/BookingForm.vue';
import { ApiError } from '@/api/errors.js';
import { HOST, PET, booking, mountWith } from './helpers.js';

vi.mock('@/api/pets.js', () => ({ listPets: vi.fn() }));
vi.mock('@/api/bookings.js', () => ({ createBooking: vi.fn() }));
const { listPets } = await import('@/api/pets.js');
const { createBooking } = await import('@/api/bookings.js');

const props = { host: HOST, checkIn: '2099-12-24', checkOut: '2100-01-02', petId: PET.id };

describe('BookingForm', () => {
    beforeEach(() => {
        listPets.mockResolvedValue({ items: [PET], next_cursor: null });
        createBooking.mockReset();
    });

    it('asks to sign in instead of showing the form to a guest', async () => {
        const { wrapper } = await mountWith(BookingForm, { props });
        expect(wrapper.text()).toContain('войдите');
        expect(wrapper.find('form').exists()).toBe(false);
    });

    it('offers to make a pet card when there is none', async () => {
        listPets.mockResolvedValue({ items: [], next_cursor: null });
        const { wrapper } = await mountWith(BookingForm, { props, signedIn: true });
        expect(wrapper.get('a.btn').text()).toBe('Завести карточку питомца');
    });

    it('counts nights and the total', async () => {
        const { wrapper } = await mountWith(BookingForm, { props, signedIn: true });
        const plain = (el) => el.text().replace(/\s+/g, ' ');
        expect(plain(wrapper.get('.sum span'))).toBe('9 ночей × 1 000 ₽');
        expect(plain(wrapper.get('.sum b'))).toBe('9 000 ₽');
    });

    it('a double click sends one request, and the button is locked meanwhile', async () => {
        let answer;
        createBooking.mockReturnValue(new Promise((resolve) => (answer = resolve)));
        const { wrapper } = await mountWith(BookingForm, { props, signedIn: true });
        const form = wrapper.get('form');
        await form.trigger('submit');
        await form.trigger('submit');
        expect(createBooking).toHaveBeenCalledTimes(1);
        expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeDefined();
        answer(booking());
        await flushPromises();
        expect(wrapper.emitted('sent')).toHaveLength(1);
    });

    it('a retry after a lost answer reuses the same Idempotency-Key', async () => {
        createBooking
            .mockRejectedValueOnce(new ApiError({ status: 0, kind: 'network' }))
            .mockResolvedValueOnce(booking());
        const { wrapper } = await mountWith(BookingForm, { props, signedIn: true });
        await wrapper.get('form').trigger('submit');
        await flushPromises();
        expect(wrapper.get('[role="alert"]').text()).toContain('Нет связи');
        await wrapper.get('form').trigger('submit');
        await flushPromises();
        const [first, second] = createBooking.mock.calls.map((call) => call[1]);
        expect(first).toBe(second);
    });

    it('shows a 422 with field errors at the fields', async () => {
        createBooking.mockRejectedValue(
            new ApiError({
                status: 422,
                kind: 'problem',
                fieldErrors: [{ field: 'check_out', message: 'Invalid value' }],
            }),
        );
        const { wrapper } = await mountWith(BookingForm, { props, signedIn: true });
        await wrapper.get('form').trigger('submit');
        await flushPromises();
        expect(wrapper.get('#req-out').attributes('aria-invalid')).toBe('true');
        expect(wrapper.get('#req-out-err').text()).toBe('Проверьте дату выезда');
    });

    it('shows a 422 without field errors as one message in the summary', async () => {
        createBooking.mockRejectedValue(
            new ApiError({
                status: 422,
                kind: 'problem',
                fieldErrors: [{ field: 'request', message: 'x' }],
            }),
        );
        const { wrapper } = await mountWith(BookingForm, { props, signedIn: true });
        await wrapper.get('form').trigger('submit');
        await flushPromises();
        expect(wrapper.get('[role="alert"]').text()).toContain('Проверьте даты');
        expect(wrapper.find('[aria-invalid="true"]').exists()).toBe(false);
    });

    it('checks the dates before calling the API', async () => {
        const { wrapper } = await mountWith(BookingForm, { props, signedIn: true });
        await wrapper.get('#req-out').setValue('2099-12-20');
        await wrapper.get('form').trigger('submit');
        expect(createBooking).not.toHaveBeenCalled();
        expect(wrapper.get('[role="alert"]').text()).toContain('Выезд должен быть позже заезда');
    });
});
