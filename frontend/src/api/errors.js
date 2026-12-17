// Errors of the API layer and what the user is told about them.
//
// The server describes errors by RFC 9457. Its `title` and `detail` are written
// for developers and in English, so they are never shown: the message comes
// from the problem `type`, then from the status, in the interface's own words.

const PROBLEM_BASE = 'https://petsitting.example/problems/';

/** Messages by the last part of the problem `type` (docs/api/openapi.yaml). */
export const USER_MESSAGES = {
    'invalid-credentials': 'Неверная почта или пароль.',
    'invalid-refresh-token': 'Вход истёк. Войдите заново.',
    unauthorized: 'Нужно войти.',
    forbidden: 'Это действие вам недоступно.',
    'not-found': 'Не нашли: объявление снято или ссылка устарела.',
    'email-taken': 'На эту почту уже есть учётная запись. Войдите или укажите другую почту.',
    'capacity-exceeded':
        'На эти даты у хозяина уже нет свободного места. Выберите другие даты или другого хозяина.',
    'booking-state': 'Бронь уже в другом состоянии. Обновите список.',
    validation: 'Проверьте выделенные поля.',
    'too-many-requests': 'Слишком много попыток подряд. Подождите минуту и повторите.',
    'review-not-allowed': 'Отзыв сейчас оставить нельзя.',
};

/** When the type is unknown or generic: by status. */
const STATUS_MESSAGES = {
    400: 'Запрос не удался. Проверьте введённые данные.',
    401: USER_MESSAGES.unauthorized,
    403: USER_MESSAGES.forbidden,
    404: USER_MESSAGES['not-found'],
    409: 'Сейчас это сделать нельзя: данные успели измениться. Обновите страницу.',
    422: USER_MESSAGES.validation,
    429: USER_MESSAGES['too-many-requests'],
};

export const UNAVAILABLE = 'Сервер недоступен. Повторите через несколько секунд.';
export const OFFLINE = 'Нет связи с сервером. Проверьте интернет и повторите.';
export const TIMEOUT = 'Сервер не ответил за 10 секунд. Повторите попытку.';

/**
 * A failed call: a problem from the server, a proxy error without one,
 * a network failure or a timeout (status 0 for the last two).
 */
export class ApiError extends Error {
    /**
     * @param {object} init
     * @param {number} init.status  HTTP status; 0 when no response came
     * @param {'problem'|'http'|'network'|'timeout'} init.kind
     * @param {string} [init.type]  problem type URI
     * @param {string} [init.requestId]  request_id, also in X-Request-ID
     * @param {{field: string, message: string}[]} [init.fieldErrors]
     * @param {number} [init.retryAfter]  seconds, from Retry-After
     */
    constructor({ status, kind, type, requestId, fieldErrors = [], retryAfter, detail }) {
        super(detail || `${kind} ${status}`);
        this.name = 'ApiError';
        this.status = status;
        this.kind = kind;
        this.type = type;
        this.requestId = requestId;
        this.fieldErrors = fieldErrors;
        this.retryAfter = retryAfter;
    }

    /** The problem type without its common prefix: 'capacity-exceeded'. */
    get code() {
        return this.type?.startsWith(PROBLEM_BASE)
            ? this.type.slice(PROBLEM_BASE.length)
            : undefined;
    }

    get userMessage() {
        if (this.kind === 'network') return OFFLINE;
        if (this.kind === 'timeout') return TIMEOUT;
        if (this.code && USER_MESSAGES[this.code]) return USER_MESSAGES[this.code];
        if (this.status >= 500) return UNAVAILABLE;
        return STATUS_MESSAGES[this.status] ?? STATUS_MESSAGES[400];
    }

    /**
     * Whether repeating the same request can succeed. A 422 or a 409 repeats
     * the same answer, so no retry button is offered for them.
     */
    get isRetryable() {
        return (
            this.kind === 'network' ||
            this.kind === 'timeout' ||
            this.status >= 500 ||
            this.status === 429
        );
    }
}

/**
 * The response does not match the schema from openapi.yaml. Showing it would
 * mean showing data the client does not understand, so it is refused instead.
 */
export class ContractError extends Error {
    /**
     * @param {string} operation  e.g. 'GET /v1/hosts'
     * @param {import('ajv').ErrorObject[]} errors
     */
    constructor(operation, errors = []) {
        super(`${operation}: ${describe(errors[0])}`);
        this.name = 'ContractError';
        this.operation = operation;
        this.errors = errors;
    }

    get userMessage() {
        return 'Сервер ответил не так, как договаривались. Мы не показываем неполные данные, повторять бесполезно: ошибка на нашей стороне.';
    }

    get isRetryable() {
        return false;
    }

    /** One line for developers: what exactly did not match. */
    get technical() {
        return describe(this.errors[0]);
    }
}

function describe(error) {
    if (!error) return 'ответ не совпал со схемой';
    const where = error.instancePath || '/';
    if (error.keyword === 'required') {
        return `в ${where} нет обязательного поля ${error.params.missingProperty}`;
    }
    return `${where}: ${error.message}`;
}
