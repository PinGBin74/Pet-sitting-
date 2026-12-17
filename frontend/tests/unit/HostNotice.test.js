import { describe, expect, it } from 'vitest';
import HostNotice from '@/components/HostNotice.vue';
import { HOST, mountWith } from './helpers.js';

describe('HostNotice', () => {
    it('as many tabs as places, the taken ones torn off', async () => {
        const { wrapper } = await mountWith(HostNotice, {
            props: { host: { ...HOST, display_name: 'Ирина', free_places: 2 } },
        });
        expect(wrapper.findAll('.tabs span')).toHaveLength(3);
        expect(wrapper.findAll('.tabs .torn')).toHaveLength(1);
        expect(wrapper.text()).toContain('Свободно мест: 2 из 3');
        expect(wrapper.get('h3').text()).toBe('Ирина');
    });

    it('says there are no reviews instead of a rating of null', async () => {
        const { wrapper } = await mountWith(HostNotice, {
            props: { host: { ...HOST, rating: null, reviews_count: 0 } },
        });
        expect(wrapper.text()).toContain('Отзывов пока нет');
    });
});
