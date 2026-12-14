# Матрица прослеживаемости

Связывает требования из [`requirements.md`](./requirements.md) с решениями, кодом и проверками.

**Порядок обновления**: матрица правится **в том же запросе на слияние**, в котором меняется требование, решение или тест. Запрос, который добавляет тест или запись о решении и не трогает матрицу, на ревью не принимается. Полнота матрицы проверяется на защите.

**Что входит**: требования, взятые в работу, — `Must` и `Should`. Требования `Could` и `Won't` вносятся, когда их берут в работу.

**Состояния**: `Записано` → `Спроектировано` → `Реализовано` → `Проверено`. «Спроектировано» — на требование ссылается запись о решении.

## Функциональные требования

| ID | Требование | Приоритет | Источник | Решение | Код | Проверка | Состояние |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `FR-01` | Профиль хоста | Must | Персона «Хост», S1 | `ADR-0006` (фото профиля) | `src/booking/api/catalog.py` | `tests/integration/test_catalog.py`; фото ещё не реализовано | Частично реализовано |
| `FR-02` | Проверка хоста модератором | Must | Персона «Модератор», S2 | `ADR-0004`, `ADR-0007` | `src/booking/api/catalog.py`; схема `hosts.status`, `hosts_rejection_has_reason` (миграция `3f9b2c1d7e40`); `PostgresHostDirectory` — только `approved` | `tests/integration/test_catalog.py`, `tests/integration/test_auth.py`, `tests/integration/test_postgres_booking_repository.py::test_schema_rejects_invalid_data` | Проверено |
| `FR-03` | Карточка питомца | Must | Персона «Владелец», S3 | — | `src/booking/api/catalog.py` | `tests/integration/test_catalog.py`, `tests/integration/test_bookings_api.py` | Проверено |
| `FR-04` | Поиск свободных проверенных хостов | Must | Персона «Владелец», S4 | `ADR-0005`, `ADR-0007` | `src/booking/api/catalog.py`; хранение: `bookings_confirmed_stay_idx`, `BookingRepository.confirmed_periods` | `tests/integration/test_catalog.py`, `tests/integration/test_postgres_booking_repository.py::test_overlap_boundaries` | Проверено |
| `FR-05` | Запрос брони | Must | Персона «Владелец», S5 | `ADR-0005`, `ADR-0007`, `ADR-0008` | `src/booking/services/create_booking.py`, `src/booking/api/bookings.py` | `tests/unit/services/test_create_booking.py`, `tests/integration/test_bookings_api.py`, `tests/integration/test_postgres.py` | Проверено |
| `FR-06` | Решение хоста по запросу | Must | Персона «Хост», S6 | `ADR-0003`, `ADR-0005`, `ADR-0007`, `ADR-0008` | `src/booking/api/bookings.py` | `tests/integration/test_bookings_api.py`, `tests/integration/test_postgres.py` | Проверено |
| `FR-07` | Фотоотчёт хоста | Must | Персона «Хост», S7 | `ADR-0006` | — | — | Спроектировано |
| `FR-08` | Просмотр отчётов владельцем | Must | Персона «Владелец», S8 | `ADR-0006` | — | — | Спроектировано |
| `FR-09` | Отмена брони владельцем | Must | Персона «Владелец», S9 | `ADR-0008` | `src/booking/api/bookings.py` | `tests/integration/test_bookings_api.py` | Проверено |
| `FR-10` | Отзыв о хосте | Must | Персона «Владелец», S10 | — | — | — | Записано |
| `FR-11` | Регистрация и вход | Must | Обратная проверка; `NFR-02` | `ADR-0004` | `src/booking/api/auth.py`, `src/booking/security.py` | `tests/integration/test_auth.py`, `tests/integration/test_auth_postgres.py` | Проверено |
| `FR-12` | Состояние заявки хоста | Should | Карта пути хоста, этап «Проверка» | — | `src/booking/api/catalog.py` | `tests/integration/test_catalog.py` | Проверено |
| `FR-13` | Истечение запроса без ответа | Should | Агрегат `Бронь`; вопрос к сессии № 2 | — | `Booking.status_at`, `src/booking/api/bookings.py` | `tests/unit/domain/test_booking_aggregate.py`, `tests/integration/test_bookings_api.py` | Проверено |

## Требования к качеству

| ID | Требование | Приоритет | Сторона | Решение | Код | Проверка | Состояние |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `NFR-01` | 95 % запросов поиска ≤ 300 мс | Should | Пользователь (владелец) | `ADR-0003`, `ADR-0007` (индекс GiST) | `src/booking/api/catalog.py` | `tests/load/smoke.js` в конвейере (порог p95 < 300 мс при 10 запросах в секунду, 0 ошибок); результаты — `docs/testing/metrics.md` | Проверено |
| `NFR-02` | Вход для операций, доступ только к своему, `404` на чужое | Must | Пользователь, оператор | `ADR-0004` | `src/booking/api/auth.py`, `catalog.py`, `bookings.py` | `tests/integration/test_auth.py`, `tests/integration/test_bookings_api.py`, `tests/integration/test_catalog.py`; будущие операции фото/отзывов ещё не покрыты | Проверено для реализованного API |
| `NFR-03` | Журнал JSON с идентификатором запроса | Should | Эксплуатация | — | `src/booking/logging.py`, `src/booking/api/middleware.py`, `src/booking/storage.py` | `tests/unit/test_logging.py`, `tests/unit/test_request_id.py`, `tests/integration/test_problem_errors.py` (скрытие параметров SQL) | Проверено |
| `NFR-04` | Данные сохраняются при перезапуске; готовность ≤ 30 с | Must | Эксплуатация | `ADR-0003`, `ADR-0006`, `ADR-0007`, `ADR-0008` | `compose.yaml` (том `pgdata`, служба `migrate`), `migrations/`, `src/booking/adapters/postgres_*.py`, `src/booking/storage.py` | `tests/integration/test_postgres_booking_repository.py`, `tests/integration/test_migrations.py`, `tests/integration/test_storage.py`, `tests/integration/test_postgres.py`; хранение фото ещё не покрыто | Частично проверено |
| `NFR-05` | Тесты ≤ 60 с, покрытие ≥ 70 %, установка ≤ 5 команд | Should | Разработка | `ADR-0003` | `.github/workflows/ci.yml`, `README.md` | Пороги конвейера: покрытие по ветвям ≥ 70 % на юнит-тестах, весь набор ≤ 60 с (`docs/testing/strategy.md`, раздел 2); время установки отдельно не измерено | Частично проверено |
| `NFR-06` | Фото: JPEG и PNG до 10 МБ, доступ сторонам брони | Must | Пользователь (владелец, хост) | `ADR-0006` | — | — | Спроектировано |

Состояния кода и проверок отражают фактическую реализацию. Статус принятия предложенных ADR командой учитывается отдельно в указателе `docs/adr/README.md`. Частичные состояния уточняют оставшиеся части требования и не означают готовность всего проекта.

## Дополнительные критерии приёмки

В ЛР 3Б покрыты `AC-04.4` и `AC-13.2`. Задачи Антона добавляют проверки повторов и конкурентных запросов на PostgreSQL.

| Критерий | Требование | Проверка |
| --- | --- | --- |
| `AC-05.5` повторная отправка запроса | `FR-05` | `tests/integration/test_bookings_api.py`, `tests/integration/test_postgres.py`: повторы и конкурентный одинаковый ключ |
| `AC-06.5` одновременное подтверждение | `FR-06` | `tests/integration/test_postgres.py`: два параллельных подтверждения, одно место |
| `AC-09.3` отмена накануне и в день заезда | `FR-09` | `tests/integration/test_bookings_api.py`: будущий заезд и день заезда |

## Обратная проверка: что в системе не следует из требований

### По пути пользователя

| Шаг пути (ЛР 1А) | Из какого требования следует |
| --- | --- |
| 2. Заполнил карточку питомца | `FR-03` |
| 3. Задал район и даты | `FR-04` |
| 4. Просмотрел проверенных хостов и отзывы | `FR-04`, `FR-10` |
| 5. Отправил запрос на бронь | `FR-05`; **входа в систему не было** → добавлено `FR-11` |
| 6. Хост подтвердил | `FR-06` |
| 7. Получил отчёты и оставил отзыв | `FR-07`, `FR-08`, `FR-10` |

Шаг 1 «Понял, что нужна передержка» происходит вне системы — требование к нему не нужно.

### По картам пути клиента и перечню ресурсов API

| Шаг пути или находка | Где найдено | Что сделано |
| --- | --- | --- |
| Хост не видит, в каком состоянии заявка и почему отказали | Карта пути хоста, этап «Проверка» | Добавлено `FR-12` (Should) |
| Хост должен видеть входящие запросы, владелец — свои брони; отдельной истории нет | `docs/api/resources.md` | Вошло в историю `FR-06` и в `FR-05` |
| Запрос без ответа хоста никогда не заканчивается | Агрегат `Бронь`, событие «Запрос брони истёк» | Добавлено `FR-13` (Should); срок подтверждается на сессии |
| Регистрация, вход и выход не следуют ни из одной истории | `docs/api/resources.md` | Добавлено `FR-11` (Must) |
