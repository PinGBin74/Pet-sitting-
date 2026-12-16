# Заметки по развёртыванию (ЛР 6Б)

## Три числа «до и после»

Замеры должны быть получены на одном и том же окружении. Заполнить после того, как Артур сделает `compose.prod.yaml` и `deploy.yml`.

| Метрика | До (одноэтапная сборка) | После (многоэтапная) | Как замерить |
|---|---|---|---|
| Размер образа `api` | — МБ | — МБ | `docker images petsitting:latest` |
| Время сборки образа | — с | — с | `time docker build -t petsitting:test .` |
| Время запуска до `/health` | — с | — с | `docker compose up -d && time curl .../health` |

**Пояснение:** «до» — образ, собранный без многоэтапной сборки (например, `FROM python:3.13-slim` с установкой dev-зависимостей и копированием всего кода). «После» — многоэтапный `Dockerfile` (как в репозитории), без `pytest` и dev-зависимостей, с `USER appuser`.

## Отличия сред

| Параметр | development (compose.yaml) | production (compose.prod.yaml) |
|---|---|---|
| Панель RabbitMQ (15672) | опубликована на 127.0.0.1 | не публикуется |
| Mailpit (8025) | опубликован на 127.0.0.1 | не используется (реальный SMTP) |
| CORS_ALLOWED_ORIGINS | `["http://localhost:5173"]` | ограниченный список |
| JWT_SECRET | пустой (случайный ключ процесса) | обязателен, из секретов |
| `restart` | `unless-stopped` | `always` |
| Порты БД | 5433 (локально) | не публикуются |
| Образ | `build: .` | из GHCR (`ghcr.io/...`) |
| Миграции | `migrate` сервис | `migrate` сервис или отдельный шаг |

## Ссылки

- `Dockerfile` — многоэтапная сборка (builder → runtime), `USER appuser`, `PYTHONUNBUFFERED=1`.
- `.dockerignore` — исключает `.git`, `.venv`, `tests/`, `docs/`.
- `compose.yaml` — базовое окружение (dev).
- `ci.yml` — job `image` (сборка образа, проверка отсутствия `pytest` в образе, проверка `/health`).
- `deploy.yml` — (ожидается от Артура) выкладка в GHCR и развёртывание.
