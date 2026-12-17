/**
 * Districts of the pilot (И-7). The API has no list of them: a district is
 * a string, and these are the administrative districts of Omsk.
 */
export const DISTRICTS = ['Центральный', 'Советский', 'Кировский', 'Ленинский', 'Октябрьский'];

/** 'в Центральном районе' */
export function inDistrict(district) {
    const known = {
        Центральный: 'Центральном',
        Советский: 'Советском',
        Кировский: 'Кировском',
        Ленинский: 'Ленинском',
        Октябрьский: 'Октябрьском',
    };
    return known[district] ? `в ${known[district]} районе` : `в районе «${district}»`;
}
