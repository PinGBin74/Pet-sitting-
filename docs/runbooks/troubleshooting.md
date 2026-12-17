# Устранение неполадок

Инструкция для эксплуатации. Каждая неполадка: **признак → причина → что проверить → как исправить**. Команды — из каталога проекта; на стенде к `docker compose` добавляется `-f compose.prod.yaml`.

Первое, что стоит сделать при любой неполадке:

```bash
docker compose ps                    # какие службы запущены и здоровы
docker compose logs --tail 50 api    # журнал — JSON, поле event называет, что произошло
```

## 1. Служба не запускается: порт занят

**Признак:** `docker compose up` падает с `Bind for 127.0.0.1:5672 failed: port is already allocated` (или 8080, 5433, 6379, 15672, 8025).

**Причина:** порт занят другим процессом или контейнером, оставшимся от прошлого запуска (часто — свой PostgreSQL, RabbitMQ или Redis на машине разработчика).

**Что проверить:**

```bash
docker ps -a --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
netstat -ano | findstr :5672         # Windows; Linux: ss -ltnp | grep 5672
```

**Как исправить:** остановить занявший порт контейнер (`docker rm -f <имя>`) или процесс. Порты 5433, 5672 и 6379 открывает только `compose.db-port.yaml` — если с этой машины к ним обращаться не нужно, запускать без него.

## 2. `api` или `migrate` сразу завершается: ошибка настроек

**Признак:** `docker compose ps` показывает `api` в состоянии `restarting` или `migrate` с `exited (1)`; `curl localhost:8080/health` не отвечает.

**Причина:** обязательная настройка не задана или неверна. Сервис проверяет все переменные при запуске и называет неверную в сообщении (значение не печатается: оно может быть секретом).

**Что проверить:**

```bash
docker compose logs api migrate | grep -A3 "Invalid configuration"
```

Типовые причины: `JWT_SECRET` пуст или короче 32 символов; не заданы `DATABASE_URL`, `BROKER_URL`, `CACHE_URL`; адрес не того вида (`CACHE_URL` должен начинаться с `redis://`, `BROKER_URL` — с `amqp://`).

**Как исправить:** задать переменную в `.env` (образец — `.env.example`) и `docker compose up -d`. Ключ: `uv run python -c 'import secrets; print(secrets.token_urlsafe(48))'`.

## 3. Запросы отвечают `503 Service Unavailable`

**Признак:** бронирование, поиск и вход отвечают `503` с заголовком `Retry-After: 5`; `/health` при этом отвечает `200`.

**Причина:** недоступна база — единственная существенная зависимость. Сервис не падает и не отвечает `500`, а честно просит повторить позже. Брокер и кеш к `503` не приводят.

**Что проверить:**

```bash
docker compose logs api | grep database.unavailable    # error_type: тип ошибки драйвера
docker compose ps db                                     # running / healthy?
docker compose logs --tail 30 db
```

**Как исправить:** `docker compose start db`. Ответы восстановятся сами, перезапуск `api` не нужен: пул соединений переподключается. Если `db` не становится `healthy` — смотреть журнал базы: чаще всего кончилось место на диске или повреждён том.

## 4. Письма не приходят

**Признак:** бронь создана, но письма нет (в разработке — не видно в `http://localhost:8025`).

**Причина** — одно из трёх, по пути события:

| Где | Как узнать | Что значит |
|---|---|---|
| Публикация | `docker compose logs api \| grep event_publish_failed` | Брокер был недоступен в момент брони: событие потеряно (известное ограничение, `async-decisions.md`) |
| Обработка | `docker compose ps worker`; `docker compose logs worker \| grep event_` | `worker` остановлен — события ждут в очереди; есть `event_retry_scheduled` — почта недоступна, идут повторы |
| Очередь отказов | панель `http://localhost:15672` → Queues → `booking.events.mail.dead` | Три попытки не удались или отказ постоянный — см. неполадку 5 |

**Как исправить:** запустить `worker` (`docker compose start worker`) — накопленные события обработаются. Почтовый сервер — `docker compose start mailpit`. Потерянное при недоступном брокере событие не восстанавливается.

## 5. Растёт очередь отказов

**Признак:** в панели брокера у `booking.events.mail.dead` или `booking.events.cache.dead` число сообщений больше нуля и растёт; в журнале `worker` — `event_dead_lettered`.

**Причина:** обработка не удалась окончательно. Вид отказа — в заголовке `failure` сообщения и в поле `reason` журнала:

| `failure` | Что это |
|---|---|
| `MailUnavailable` | Почтовый сервер не ответил три попытки подряд |
| `MailRejected`, `MissingRecipient` | Почтовый сервер отказал или адресата нет — повтор не поможет |
| `UnclassifiedFailure: <тип>` | Дефект кода обработчика; трасса — в журнале `worker`, событие `event_handler_crashed` |
| `InvalidMessage` | Сообщение не читается как событие |

**Что проверить:** в панели брокера → очередь `.dead` → **Get messages** (режим *Nack message requeue true*, чтобы не удалить): заголовки `attempt`, `failure`, `failed_at`, тело с `id` и `kind` события.

**Как исправить:** устранить причину (поднять почту, исправить код), затем вернуть сообщения в работу — порядок в `docs/runbooks/async.md`, раздел «Очередь отказов».

## 6. `worker` перезапускается по кругу или пишет `event_worker_unavailable`

**Признак:** `docker compose ps worker` — `restarting`, или в журнале каждую секунду `event_worker_unavailable`.

**Причина:**

- брокер или кеш недоступны — `worker` ждёт их и переподключается сам, это не неполадка, пока они не запущены;
- в журнале брокера `PRECONDITION_FAILED - inequivalent arg 'type'` — в томе брокера остался обмен с тем же именем другого вида (после смены схемы маршрутизации).

**Что проверить:**

```bash
docker compose logs --tail 20 worker
docker compose logs broker | grep -i precondition
```

**Как исправить:** запустить брокер и кеш (`docker compose start broker cache`). При `PRECONDITION_FAILED` — удалить старый обмен в панели брокера (Exchanges → обмен → Delete) или, в разработке, пересоздать том брокера: `docker compose down` и `docker volume rm petsitting_brokerdata`.
