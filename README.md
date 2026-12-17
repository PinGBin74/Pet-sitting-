# Передержка рядом

Платформа, где владелец кошки или собаки находит проверенного модератором частного хоста для передержки на время отъезда, бронирует его на свои даты и получает фотоотчёты о питомце.

**Команда**: Ирина (@irenandko), Артур (@whohess), Антон (@PinGBin174)
**Курс**: Технологии разработки программных систем, ОмГТУ, 09.03.01
**Предметная область**: передержка питомцев у частных хостов

## О проекте

Владельцы кошек и собак, уезжающие на 2–14 дней, сейчас ищут передержку в чатах и на досках объявлений, где нельзя проверить человека и неизвестно, как питомец проводит время. Мы делаем веб-сервис для одного городского района, в котором:

- хост создаёт профиль, а модератор вручную проверяет его и ставит отметку «проверен»;
- владелец один раз заполняет карточку питомца и ищет свободных проверенных хостов по району и датам;
- владелец отправляет запрос брони, хост подтверждает или отклоняет;
- во время передержки хост публикует фотоотчёты, после завершения владелец оставляет отзыв.

Подробности — в [docs/requirements.md](docs/requirements.md).

## Как запустить

### Что нужно установить

- [Git](https://git-scm.com/)
- [uv](https://docs.astral.sh/uv/) — менеджер Python и зависимостей; нужную версию Python (3.13) он ставит сам по файлу `.python-version`
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) с Compose; на Windows — с механизмом WSL 2

Проверка: `uv --version` и `docker run --rm hello-world` выполняются без ошибок.

> **Windows:** держите репозиторий внутри WSL (`~/projects/...`), а не в `/mnt/c/...` — иначе сборка и тесты идут в разы медленнее.

### Полностью в контейнерах

Создайте `.env` из `.env.example` и заполните `JWT_SECRET` случайной строкой от 32 символов (`uv run python -c 'import secrets; print(secrets.token_urlsafe(48))'`).

```bash
docker compose up -d --build
curl http://localhost:8080/health          # {"status":"ok"}
```

Служба `migrate` применяет миграции Alembic и завершается, `api` стартует только после неё. Пустой или короткий `JWT_SECRET` останавливает сервис.

Рядом поднимаются брокер RabbitMQ, кеш Valkey и почта-заглушка mailpit (ЛР 6А):

| Служба | Зачем | Только для разработки |
| --- | --- | --- |
| `db` | PostgreSQL — единственная существенная зависимость: без неё сервис отвечает `503` | — |
| `broker` | События о бронях для обработчика | панель `http://localhost:15672`, `petsitting` / `petsitting` |
| `cache` | Кеш поиска хостов и отметки обработанных событий | — |
| `mailpit` | Принимает письма и показывает их, никуда не отправляя | `http://localhost:8025` |

Брокер и кеш — несущественные зависимости: `api` ждёт только их запуска, не готовности, и работает без них. Проверить: `docker compose stop broker cache` — бронирование и поиск отвечают; `docker compose stop db` — `503` с `Retry-After`.
Остановить: `docker compose down`. Данные базы хранятся в томе и переживают перезапуск.

Данные для разработки (пользователи, хост, питомец) — из `seeds/`; загрузку можно
повторять, дубликатов не будет:

```bash
cat seeds/*.sql | docker compose exec -T db psql -U petsitting -d petsitting
```

### Клиентская часть (ЛР 8)

Вместе с сервисом поднимается `frontend`: `http://localhost:3001`. Это `nginx` с собранным приложением на Vue; запросы к `/api/` он передаёт в `api`, поэтому cookie входа работает без настроек CORS. Решения — [ADR-0009](docs/adr/0009-frontend-stack.md), что клиент берёт из API — [`docs/api/consumer-expectations.md`](docs/api/consumer-expectations.md).

Разработка с горячей перезагрузкой — Node.js 22, API запущен на `localhost:8080`:

```bash
cd frontend
npm ci
npm run dev                  # http://localhost:5173, /api проксируется на :8080
npm run lint && npm test     # линтер и компонентные тесты
npm run schemas              # после правки openapi.yaml: пересобрать схемы ответов
```

Проверки против поднятого окружения (`docker compose up -d` и данные из `seeds/`):

```bash
npx playwright install chromium
npm run test:contract        # ожидания потребителя против настоящего API
npm run test:e2e             # сквозной сценарий, двойное нажатие, сломанный контракт, отказ API
npm run test:a11y            # axe-core, WCAG 2.1 A и AA, на всех экранах
```

В PowerShell: `Get-Content seeds\*.sql | docker compose exec -T db psql -U petsitting -d petsitting`.

### Локально, для разработки

Порты базы, брокера и кеша наружу по умолчанию не открыты. Для запуска сервиса
через `uv run` они поднимаются с файлом `compose.db-port.yaml` — он открывает их на
`127.0.0.1`: база на 5433, брокер на 5672, кеш на 6379 (эти адреса и указаны в `.env.example`).

```bash
uv sync                      # поставить Python и зависимости ровно по uv.lock
cp .env.example .env         # создать локальную конфигурацию
docker compose -f compose.yaml -f compose.db-port.yaml up -d db broker cache mailpit
uv run alembic upgrade head  # применить миграции
uv run python -m booking     # запустить сервис
```

Сервис — на `http://localhost:8080`, описание API — на `http://localhost:8080/docs`.

В `.env` заполните `JWT_SECRET` перед запуском. Обновляющий токен передаётся только cookie `HttpOnly; Secure; SameSite=Strict`, путь `/v1/auth` по OpenAPI. Для браузерного входа и обновления нужен HTTPS (локально используйте TLS-прокси); токен доступа передаётся как `Authorization: Bearer`. Доступ действует 15 минут, обновление — 7 дней с ротацией. После выхода обновление отозвано, ранее выданный доступ действует до истечения 15 минут (ADR-0004).

Согласованный контракт — `docs/api/openapi.yaml`. Реализованные операции проверяются по его JSON Schema. Списки возвращают `items` и `next_cursor`; в следующем запросе передавайте `cursor`. Создание брони требует `Idempotency-Key` длиной 8–128 символов: первый ответ `201`, повтор с тем же телом в течение 24 часов — `200`. Для входа разрешены 5 попыток в минуту. Дата прививки обязательна для новых карточек; старые записи без фактической даты нужно заполнить перед использованием — API даты не придумывает.

Роль `moderator` назначается оператором в БД существующему пользователю. HTTP-регистрация всегда создаёт обычного пользователя и не принимает роль. Данные в `seeds/` не содержат открытых паролей; для проверки входа зарегистрируйте отдельного пользователя через API.

Список выполненных задач и границы текущего API: [docs/anton-tasks.md](docs/anton-tasks.md).

### Тесты и проверки

```bash
uv run pytest tests/unit --cov                              # быстрый прогон, ~5 с: модульные тесты и покрытие по ветвям
uv run pytest -m "not postgres"                             # всё, что не требует Docker
uv run pytest                                               # весь набор
uv run ruff format --check .                                # форматирование
uv run ruff check .                                         # линтер
uv run mypy src/                                            # типы
uv run python scripts/query_plans.py                        # планы запросов на 50 000 броней
```

Тесты хранилища и миграций поднимают PostgreSQL в контейнере сами — нужен запущенный Docker.

Те же проверки выполняет конвейер на каждый запрос на слияние. Порог покрытия — 70 % по ветвям, замеряется на модульных тестах.

Тесты разложены по уровням: `tests/unit` — правила без внешних систем, `tests/integration` — хранилище и API с базой, `tests/contract` — соответствие `docs/api/openapi.yaml`. Пометки уровней ставятся по каталогу, пометка `postgres` — по фикстурам (`tests/conftest.py`).

Тесты с пометкой `postgres` поднимают PostgreSQL в контейнере сами. Чтобы взять уже запущенный сервер, укажите его адрес:

```bash
PETSITTING_TEST_DATABASE_URL="postgresql://…" uv run pytest -m postgres
```

Каждый процесс прогона создаёт на этом сервере свою временную базу и удаляет её в конце, поэтому пользователю нужно право `CREATEDB`. Так делает конвейер: PostgreSQL там запущен службой. Параллельный прогон — `uv run pytest -n 4`; хрупкие тесты и как их ищем — [`docs/testing/flaky.md`](docs/testing/flaky.md).

Нагрузочная проверка `NFR-01` идёт против запущенного сервиса (`docker compose up -d`), k6 — в контейнере:

```bash
docker compose exec -T db psql -U petsitting -d petsitting -v hosts=100 -v other_hosts=0 -v bookings=2000 < tests/load/data.sql
docker run --rm -v "$PWD:/work" -w /work grafana/k6 run -e BASE_URL=http://host.docker.internal:8080 tests/load/smoke.js
```

Пороги качества и почему именно такие — [`docs/testing/strategy.md`](docs/testing/strategy.md), текущие значения — [`docs/testing/metrics.md`](docs/testing/metrics.md).

## Как внести изменение

1. Обновите основную ветку: `git switch main && git pull`
2. Создайте ветку от `main`: `git switch -c feat/SCRUM-<номер>-<короткое-описание>`
3. Внесите изменения, закоммитьте по [соглашению о коммитах](CONTRIBUTING.md#формат-коммитов)
4. Добавьте запись в [CHANGELOG.md](CHANGELOG.md)
5. Отправьте ветку и откройте запрос на слияние — шаблон описания подставится автоматически
6. Дождитесь зелёного конвейера и ревью другого участника, затем слейте способом squash

Прямая запись в `main` запрещена. Подробные правила — в [CONTRIBUTING.md](CONTRIBUTING.md).

## Настройка окружения разработчика

Нужны Git и uv (см. «Как запустить»).

```bash
git clone <адрес репозитория>
cd <папка репозитория>

# Окончания строк: Windows
git config --global core.autocrlf true
# Окончания строк: macOS и Linux
git config --global core.autocrlf input

# Локальные хуки: проверяют оформление до коммита
pip install pre-commit
pre-commit install
pre-commit run --all-files
```

## Документация

| Документ | Содержание |
| --- | --- |
| [docs/requirements.md](docs/requirements.md) | Предметная область, проблема, персоны, путь пользователя, MVP, границы |
| [docs/customer-journey-map.md](docs/customer-journey-map.md) | Карта пути клиента для владельца, хоста и модератора |
| [docs/user-story-map.md](docs/user-story-map.md) | Карта историй, позвоночник MVP, критерии приёмки, бэклог |
| [docs/roadmap.md](docs/roadmap.md) | Дорожная карта по вехам курса |
| [docs/gantt.md](docs/gantt.md) | План семестра, контрольные точки, буфер |
| [docs/process.md](docs/process.md) | Команда и зоны ответственности, DoR, DoD, ритм, инструменты |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Правила веток, коммитов, запросов на слияние и ревью |
| [CHANGELOG.md](CHANGELOG.md) | Журнал изменений |

## Лицензия

MIT. Текст — в [LICENSE](LICENSE).
