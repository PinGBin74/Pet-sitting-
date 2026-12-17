import { ref, shallowRef } from 'vue';

/**
 * Loading, success and failure of one screen's data in one place; "empty" is
 * decided by the screen, since only it knows what empty means.
 *
 * When `run` is called again before the previous call finished (the user
 * changed the dates twice), only the last answer is kept: an older one that
 * arrives later must not overwrite it.
 *
 * @template T
 * @param {(...args: any[]) => Promise<T>} loader
 */
export function useAsyncState(loader) {
    const data = shallowRef(null);
    const error = shallowRef(null);
    const isLoading = ref(false);
    let latest = 0;

    async function run(...args) {
        const call = ++latest;
        isLoading.value = true;
        error.value = null;
        try {
            const result = await loader(...args);
            if (call === latest) data.value = result;
        } catch (caught) {
            if (call === latest) {
                error.value = caught;
                data.value = null;
            }
        } finally {
            if (call === latest) isLoading.value = false;
        }
    }

    return { data, error, isLoading, run };
}
