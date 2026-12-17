const rules = new Intl.PluralRules('ru-RU');

/**
 * Russian plural: plural(5, ['ночь', 'ночи', 'ночей']) → 'ночей'.
 * @param {number} n
 * @param {[string, string, string]} forms  one, few, many
 */
export function plural(n, [one, few, many]) {
    const form = rules.select(n);
    return form === 'one' ? one : form === 'few' ? few : many;
}

const rub = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 0 });

/** '1 000 ₽' with no-break spaces */
export function money(amount) {
    return `${rub.format(amount)}\u00a0₽`.replace(/\s/g, '\u00a0');
}

const decimal = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 1 });

/** '4,8' */
export function number(value) {
    return decimal.format(value);
}

/** Species as the person says it; an unknown one is «другое» (openapi.yaml). */
export function speciesName(species) {
    return { cat: 'Кошка', dog: 'Собака' }[species] ?? 'Другое';
}
