/**
 * Where to go after signing in. Only a path inside this site: an address
 * like //evil.example or https://… in ?next= would be an open redirect.
 */
export function safeNext(value, fallback = '/') {
    return typeof value === 'string' && value.startsWith('/') && !value.startsWith('//')
        ? value
        : fallback;
}
