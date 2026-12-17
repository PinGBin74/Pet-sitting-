import { describe, expect, it } from 'vitest';
import { mount } from '@vue/test-utils';
import AsyncBoundary from '@/components/AsyncBoundary.vue';
import { ApiError, ContractError } from '@/api/errors.js';

const render = (props) =>
    mount(AsyncBoundary, {
        props,
        slots: { default: '<p>Данные</p>', empty: '<p>Пусто, вот что делать</p>' },
    });

describe('AsyncBoundary', () => {
    it('loading: announces it and shows no data', () => {
        const w = render({ isLoading: true, loadingText: 'Загружаем объявления' });
        expect(w.get('[role="status"]').text()).toBe('Загружаем объявления');
        expect(w.text()).not.toContain('Данные');
    });

    it('success: shows the data', () => {
        expect(render({}).text()).toContain('Данные');
    });

    it('empty is not a failure: no alert, the action instead', () => {
        const w = render({ isEmpty: true });
        expect(w.text()).toContain('Пусто, вот что делать');
        expect(w.find('[role="alert"]').exists()).toBe(false);
    });

    it('failure wins over empty, with the request id and a retry', async () => {
        const error = new ApiError({ status: 503, kind: 'problem', requestId: 'req-42' });
        const w = render({ isEmpty: true, error });
        expect(w.get('[role="alert"]').text()).toContain('req-42');
        await w.get('button').trigger('click');
        expect(w.emitted('retry')).toHaveLength(1);
    });

    it('no retry for an error that repeats itself', () => {
        const w = render({ error: new ApiError({ status: 422, kind: 'problem' }) });
        expect(w.find('button').exists()).toBe(false);
    });

    it('a contract error says what did not match and offers no retry', () => {
        const error = new ContractError('GET /v1/hosts', [
            {
                keyword: 'required',
                instancePath: '/items/0',
                params: { missingProperty: 'price_per_night' },
            },
        ]);
        const w = render({ error });
        expect(w.text()).toContain('не так, как договаривались');
        expect(w.text()).toContain('price_per_night');
        expect(w.find('button').exists()).toBe(false);
    });
});
