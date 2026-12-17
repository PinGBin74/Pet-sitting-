# Асинхронная часть: инструкция по эксплуатации

Как устроена и как обслуживать доставку событий: брокер, очереди, очередь отказов, кеш поиска. Почему устроено так — `docs/architecture/async-decisions.md`. Неполадки по признакам — `troubleshooting.md`.

## Что где работает

| Служба | Что делает | Существенна? |
|---|---|---|
| `api` | Публикует событие после фиксации транзакции (`event_published`); читает поиск через кеш | — |
| `broker` (RabbitMQ) | Хранит события до обработки | Нет: без него брони создаются, события теряются |
| `worker` | Два потребителя: письма и сброс кеша | Нет: без него события копятся в очередях |
| `cache` (Valkey) | Кеш поиска хостов; отметки обработанных событий | Нет для поиска (промах); для `worker` — ждёт его |
| `mailpit` | Почта-заглушка в разработке, `http://localhost:8025` | Нет |
| `db` (PostgreSQL) | Источник истины | **Да**: без неё `503` |

Панель брокера (только разработка): `http://localhost:15672`, `petsitting` / `petsitting`.

## Путь события

```text
api: commit → publish ──► обмен booking.topic (topic)
                            ├─ booking.*, host.*                        ──► booking.events.mail  ──► письмо
                            └─ booking.confirmed, booking.cancelled,
                               host.approved                            ──► booking.events.cache ──► сброс кеша поиска
```

Одно событие в журналах находится по `event_id`:

```bash
docker compose logs api worker | grep <event_id>
```

Ожидаемая последовательность: `event_published` (api) → `event_received` → `event_processed` (worker, по разу на каждую очередь, куда событие попало). Повторная доставка того же события — `event_already_processed`: действие не повторяется.

## Очереди

| Очередь | Назначение | Норма |
|---|---|---|
| `booking.events.mail` | Письма | 0, кратко больше при всплеске |
| `booking.events.cache` | Сброс кеша поиска | 0 |
| `booking.events.<…>.retry.<N>` | Повтор через N секунд; создаётся при первом повторе с такой выдержкой | 0–несколько, сами пустеют |
| `booking.events.<…>.dead` | Очередь отказов | **0**; больше — разобраться |

```bash
docker compose exec broker rabbitmqctl list_queues name messages messages_unacknowledged
```

`messages_unacknowledged` больше нуля — `worker` сейчас обрабатывает сообщение (не больше одного на очередь).

## Повторы

Временный отказ (почта или Valkey недоступны) — до трёх попыток: выдержка около 1–2 с перед второй, 2–4 с перед третьей, затем очередь отказов. Постоянный отказ (адресата нет, почтовый сервер отказал, дефект кода) не повторяется — сразу в очередь отказов. В журнале `worker`: `event_retry_scheduled` с номером следующей попытки и выдержкой, затем `event_dead_lettered`.

Проверить вручную: `docker compose stop mailpit`, создать бронь, смотреть `docker compose logs -f worker` — три `event_received` с растущей выдержкой, затем `event_dead_lettered` с `reason: MailUnavailable`. Вернуть: `docker compose start mailpit`.

## Очередь отказов

**Посмотреть сообщения, не удаляя:** панель → Queues → `booking.events.mail.dead` → Get messages, Ack mode *Nack message requeue true*. В заголовках: `attempt` — на какой попытке, `failure` — вид отказа, `failed_at` — когда, `consumer` — чья очередь.

**Вернуть в работу после устранения причины.** В панели: очередь `.dead` → Get messages с Ack mode *Automatic ack*, скопировать тело и заголовок `attempt` нужного сообщения → Exchanges → `(AMQP default)` → Publish message, Routing key — исходная очередь (`booking.events.mail`), Properties `delivery_mode=2`, Headers `attempt=1`, тело — скопированное. Дедупликация не помешает: неудачная обработка отметку «обработано» не ставит.

**Если причина не устранима** (адресата нет): сообщение не возвращать. Очистить очередь отказов (Purge) — только после того, как каждое сообщение разобрано.

## Кеш поиска

Результат поиска хранится 5 секунд (`HOSTS_CACHE_TTL_SECONDS`) и сбрасывается событием подтверждения или отмены брони и одобрения хоста. Сброс — смена поколения ключей, старые записи истекают сами.

```bash
docker compose exec cache valkey-cli get booking:hosts:generation     # текущее поколение
docker compose exec cache valkey-cli --scan --pattern 'booking:hosts:page:*' | head
docker compose exec cache valkey-cli set booking:hosts:generation manual-$(date +%s)   # сбросить вручную
```

Кеш недоступен — поиск идёт в базу, медленнее, но отвечает. Отметки обработанных событий: `booking:processed:<очередь>:<event_id>` — значение `done` или маркер аренды; срок 24 часа.

## Признаки неполадок

| Признак | Где смотреть | Что значит |
|---|---|---|
| `event_publish_failed` в журнале `api` | `docker compose logs api` | Брокер был недоступен: событие потеряно |
| Растёт `booking.events.mail` | `list_queues` | `worker` остановлен или не успевает |
| Не пуста очередь `.dead` | панель / `list_queues` | Окончательные отказы — разобрать |
| `event_handler_crashed` | `docker compose logs worker` | Дефект кода обработчика, трасса там же |
| `event_worker_unavailable` раз в секунду | `docker compose logs worker` | Брокер или Valkey недоступны |
| Поиск не видит новую бронь дольше 5 с | — | Не работает потребитель `booking.events.cache` |

## Четыре проверки на отключённую зависимость

```bash
docker compose stop broker   # бронирование 201, в журнале api event_publish_failed
docker compose start broker
docker compose stop cache    # поиск 200 (из базы); worker ждёт Valkey
docker compose start cache
docker compose stop worker   # создать бронь: событие ждёт в booking.events.mail
docker compose start worker  # event_processed по тому же event_id
docker compose stop db       # бронирование и поиск 503 с Retry-After
docker compose start db
```
