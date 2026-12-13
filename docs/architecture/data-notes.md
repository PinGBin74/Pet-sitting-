# Заметки о данных: схема, расхождения, планы запросов

## Расхождения схемы с моделью данных ЛР 2Г

Модель — [`docs/architecture/data/model.mmd`](./data/model.mmd), схема — миграции
в `migrations/versions/`. Модель обновлена вместе со схемой в ЛР 4А: роли,
даты передержки, уникальные ключи, таблица фото отчёта.

| Модель ЛР 2Г | Схема | Причина | Решение |
| --- | --- | --- | --- |
| `USERS.role`: `visitor / admin` | `user / moderator` (миграция `3f9b2c1d7e40`) | `visitor / admin` пришли из примера с коворкингом; в `docs/api/resources.md` роли — «пользователь» и `moderator` | Схема и модель исправлены |
| `BOOKINGS.starts_at / ends_at` (`timestamptz`) | `check_in / check_out` (`date`) | Передержка — набор ночей, границы — даты (`StayPeriod`); момент времени давал сдвиг даты на часовой пояс | Переход приёмом «расширяй-затем-сжимай», три выпуска (ниже) |
| Нет | `CHECK` для И-6 (цена > 0), И-7 (район), И-8 (причина отказа), непустой породы | Первая схема их не выражала | Миграция `3f9b2c1d7e40` |
| Ограничение исключения `bookings_no_overlap` в первой схеме | Снято (миграция `b7e05f9a2d18`) | Разрешало хосту одну подтверждённую бронь на ночь, а вместимость бывает больше 1 | Вместимость проверяется при подтверждении под блокировкой строки хоста — ADR-0005, ADR-0007 |
| Нет `BOOKING_PARTICIPANTS` | Таблица была в первой схеме, удалена (миграция `8d21e6a4b5c3`) | Участники брони — остаток примера с коворкингом, ни одного требования на них нет | Удалено из схемы и из агрегата |
| `REPORTS`, `REPORT_PHOTOS`, `REVIEWS` | **Нет таблиц** | Отчёты и отзывы — `FR-07`, `FR-08`, `FR-10`, в ЛР 4А не нужны | Отложено до работы, в которой появятся сценарии |
| `USERS` (в методичке — `visitors`) | `users` | В методичке пример переименовывает `USERS` в `visitors`; у нас «Пользователь» — термин глоссария (`User`) | Имя таблицы по глоссарию |

**Инварианты, которые выражены в базе:** И-1 (не меньше одной ночи) —
`bookings_stay_at_least_one_night`; И-4 (снимок питомца) — `pet_snapshot NOT NULL`;
И-5 (вместимость ≥ 1), И-6, И-7, И-8, И-10 (вес > 0) — `CHECK` у `hosts` и `pets`.
**Не выражены:** И-2, И-3 (переходы состояний брони) — зависят от предыдущего
состояния, проверяются агрегатом `Booking`; вместимость по ночам — считает строки,
проверяется сценарием подтверждения.

## Планы запросов

Скрипт [`scripts/query_plans.py`](../../scripts/query_plans.py) поднимает PostgreSQL 17
в контейнере, применяет миграции, заливает 50 000 броней (500 хостов, 5 000 владельцев,
статусы поровну, периоды за два года) и снимает `EXPLAIN (ANALYZE, BUFFERS)` для каждого
запроса с индексом и без него (индекс удаляется внутри точки сохранения, которая
откатывается). Повторить: `uv run python scripts/query_plans.py`.

| Запрос | Индекс | Без индекса | С индексом |
| --- | --- | --- | --- |
| Подтверждённые брони хоста, пересекающие период (`BookingRepository.confirmed_periods`) | `bookings_confirmed_stay_idx` (GiST, частичный по `status = 'confirmed'`) | Seq Scan, 863 страницы, 3,7 мс | Index Scan, 5 страниц, 0,09 мс |
| Мои брони, свежие сверху (`GET /v1/bookings?as=owner`, ЛР 4Б) | `bookings_owner_recent_idx` (`owner_id, check_in DESC`) | Seq Scan + Sort, 863 страницы, 1,8 мс | Bitmap Index Scan, 13 страниц, 0,07 мс |
| Есть ли у владельца карточка питомца (`PetCatalog.has_any`, AC-05.3), владелец без питомцев | `pets_owner_idx` (миграция `a5d3f8b21c09`) | Seq Scan по всем 5 000 карточкам, 67 страниц, 0,2 мс | Index Only Scan, 2 страницы, 0,03 мс |

**Выводы.** Все три индекса используются планом. Время без индекса растёт с числом
строк, с индексом — нет: при 50 000 броней разница уже в 8–40 раз по времени и
в 60–170 раз по прочитанным страницам. Поиск по идентификатору (`get`, `find_verified`,
`snapshot`) идёт по первичному ключу и отдельных индексов не требует.

**Удалённые индексы.** `bookings_active_start_idx` («брони на дату», пример с коворкингом)
не обслуживал ни одного запроса сервиса — удалён миграцией `f1063c7d8e95` вместе с
колонкой `starts_at`. `bookings_confirmed_period_idx` по `tstzrange` заменён индексом
по `daterange` в миграции `e92d5b0c4a17`.

<details>
<summary>Полные планы</summary>

Объём: 50000 броней, 500 хостов, 5000 владельцев.

### Подтверждённые брони хоста, пересекающие период (сценарий «создать бронь», FR-05/FR-06)

Индекс `bookings_confirmed_stay_idx`.

**Без индекса:**

```text
Seq Scan on bookings (actual time=0.723..3.691 rows=2 loops=1)
  Filter: ((host_id = '815ad1c0-58df-1b7b-a9c0-998e2aa8a7b4'::uuid) AND (status = 'confirmed'::text) AND (daterange(check_in, check_out, '[)'::text) && '[2026-03-10,2026-03-17)'::daterange))
  Rows Removed by Filter: 49998
  Buffers: shared hit=863
Planning:
  Buffers: shared hit=5
Planning Time: 0.088 ms
Execution Time: 3.699 ms
```

**С индексом:**

```text
Index Scan using bookings_confirmed_stay_idx on bookings (actual time=0.057..0.072 rows=2 loops=1)
  Index Cond: ((host_id = '815ad1c0-58df-1b7b-a9c0-998e2aa8a7b4'::uuid) AND (daterange(check_in, check_out, '[)'::text) && '[2026-03-10,2026-03-17)'::daterange))
  Buffers: shared hit=5
Planning:
  Buffers: shared hit=57
Planning Time: 0.361 ms
Execution Time: 0.094 ms
```

### Мои брони, свежие сверху (GET /v1/bookings?as=owner, ЛР 4Б)

Индекс `bookings_owner_recent_idx`.

**Без индекса:**

```text
Limit (actual time=1.809..1.811 rows=10 loops=1)
  Buffers: shared hit=863
  ->  Sort (actual time=1.808..1.809 rows=10 loops=1)
        Sort Key: check_in DESC
        Sort Method: quicksort  Memory: 26kB
        Buffers: shared hit=863
        ->  Seq Scan on bookings (actual time=0.263..1.797 rows=10 loops=1)
              Filter: (owner_id = '24c9e15e-52af-c47c-225b-757e7bee1f9d'::uuid)
              Rows Removed by Filter: 49990
              Buffers: shared hit=863
Planning:
  Buffers: shared hit=5
Planning Time: 0.083 ms
Execution Time: 1.833 ms
```

**С индексом:**

```text
Limit (actual time=0.036..0.038 rows=10 loops=1)
  Buffers: shared hit=13
  ->  Sort (actual time=0.036..0.036 rows=10 loops=1)
        Sort Key: check_in DESC
        Sort Method: quicksort  Memory: 26kB
        Buffers: shared hit=13
        ->  Bitmap Heap Scan on bookings (actual time=0.017..0.026 rows=10 loops=1)
              Recheck Cond: (owner_id = '24c9e15e-52af-c47c-225b-757e7bee1f9d'::uuid)
              Heap Blocks: exact=10
              Buffers: shared hit=13
              ->  Bitmap Index Scan on bookings_owner_recent_idx (actual time=0.011..0.011 rows=10 loops=1)
                    Index Cond: (owner_id = '24c9e15e-52af-c47c-225b-757e7bee1f9d'::uuid)
                    Buffers: shared hit=3
Planning:
  Buffers: shared hit=38
Planning Time: 0.255 ms
Execution Time: 0.074 ms
```

### Есть ли у владельца карточка питомца (AC-05.3)

Индекс `pets_owner_idx`.

**Без индекса:**

```text
Result (actual time=0.195..0.195 rows=1 loops=1)
  Buffers: shared hit=67
  InitPlan 1
    ->  Seq Scan on pets (actual time=0.193..0.194 rows=0 loops=1)
          Filter: (owner_id = '1fd69ccb-7782-73ed-1407-818da3c3934d'::uuid)
          Rows Removed by Filter: 5000
          Buffers: shared hit=67
Planning:
  Buffers: shared hit=5
Planning Time: 0.075 ms
Execution Time: 0.203 ms
```

**С индексом:**

```text
Result (actual time=0.011..0.012 rows=1 loops=1)
  Buffers: shared hit=2
  InitPlan 1
    ->  Index Only Scan using pets_owner_idx on pets (actual time=0.010..0.010 rows=0 loops=1)
          Index Cond: (owner_id = '1fd69ccb-7782-73ed-1407-818da3c3934d'::uuid)
          Heap Fetches: 0
          Buffers: shared hit=2
Planning:
  Buffers: shared hit=22
Planning Time: 0.209 ms
Execution Time: 0.025 ms
```

</details>

## Приём «расширяй-затем-сжимай»

Применён к необратимому для работающего сервиса изменению — замене
`starts_at / ends_at` (`timestamptz`) на `check_in / check_out` (`date`).
Каждый выпуск совместим с кодом предыдущего, поэтому сервис обновляется
без остановки, а код можно откатить на шаг назад.

| Выпуск | Миграция | Схема | Код пишет | Код читает |
| --- | --- | --- | --- | --- |
| 0.9.0 — расширение | `c4a8e1f37b62` | Новые колонки, допускают `NULL`, заполнены из старых | обе пары | старую |
| 0.9.1 — переключение | `e92d5b0c4a17` | Новые колонки `NOT NULL`, `CHECK`, индекс по `daterange` | обе пары | новую |
| 0.9.2 — сжатие | `f1063c7d8e95` | Старые колонки и индексы на них удалены | новую | новую |

Почему нельзя одной миграцией: экземпляр 0.8.x, работающий во время выкладки,
пишет только `starts_at / ends_at`; если колонки `check_in / check_out` уже
`NOT NULL`, его запись упадёт, а если старых колонок уже нет — упадёт и чтение.
Миграция 0.9.1 поэтому ещё раз дозаполняет строки, которые такой экземпляр
мог записать после 0.9.0.
