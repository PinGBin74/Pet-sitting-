# Ожидания потребителя: клиентская часть

Что клиент (`frontend/`, ЛР 8) берёт из API и на что опирается. Документ — договор с серверной частью: переименовать или убрать поле, которое здесь названо, — несовместимое изменение, даже если описание API разрешает его как необязательное.

Каждое ожидание проверяется контрактным тестом против поднятого сервиса: `frontend/tests/contract/consumer.test.js` (`npm run test:contract`). Кроме того, клиент при каждом ответе сверяет его со схемой из `openapi.yaml`: несовпадение показывается как ошибка контракта, а не как пустой экран.

## Операции

| Операция | Экран | Что читает клиент | Что для него важно |
| --- | --- | --- | --- |
| `POST /v1/users` | Регистрация | Только код ответа | `409` с `type` `…/email-taken` — почта занята; `422` с `errors[].field` (`email`, `password`, `display_name`) |
| `POST /v1/auth/token` | Вход | `access_token` | Обновляющий маркер — в cookie `refresh_token` с `HttpOnly`; `401` с `type` `…/invalid-credentials`; `429` с `Retry-After` |
| `POST /v1/auth/refresh` | Любой, после `401` и после перезагрузки | `access_token` | Маркер берётся из cookie; новая cookie заменяет старую; `401` с `type` `…/invalid-refresh-token` завершает сессию, любой другой отказ — нет |
| `POST /v1/auth/logout` | Шапка | Только код ответа | Клиент выходит и при отказе: стирает маркер у себя |
| `GET /v1/hosts` | Поиск | `items[].id`, `display_name`, `price_per_night`, `capacity`, `free_places`, `rating`, `reviews_count`, `about`; `next_cursor` | `rating: null` — «отзывов пока нет»; `free_places` не больше `capacity`; пустой `items` — не ошибка |
| `GET /v1/hosts/{host_id}` | Объявление | `display_name`, `district`, `price_per_night`, `capacity`, `rating`, `reviews_count`, `about` | Открыто без входа; `404` — «объявления нет» |
| `GET /v1/pets` | Объявление, поиск, питомцы | `items[].id`, `species`, `breed`, `weight_kg`, `vaccinated_on`, `notes` | Неизвестный `species` показывается как «другое» |
| `POST /v1/pets` | Питомцы | Созданная карточка целиком | `422` с `errors[].field` (`species`, `breed`, `weight_kg`, `vaccinated_on`) |
| `POST /v1/bookings` | Объявление | `id`, `expires_at` | Ключ `Idempotency-Key` — один на намерение: повтор с тем же ключом даёт `200` и ту же бронь. `409` с `type` `…/capacity-exceeded` — мест нет. `422` с полями `check_in`, `check_out`, `pet_id` — у полей, без полей — общим сообщением |
| `GET /v1/bookings?as=owner` | Мои брони | `items[].id`, `status`, `check_in`, `check_out`, `expires_at`, `pet.breed`, `pet.species`, `pet.weight_kg`, `counterpart_contact`, `host.display_name`, `host.district`, `host.price_per_night` | Заезд позже — выше. Неизвестный `status` показывается как есть и без действий |
| `POST /v1/bookings/{booking_id}/cancellation` | Мои брони | `status` | Тело `{}`; `409` с `type` `…/booking-state` — бронь уже нельзя отменить |

`…/` — это `https://petsitting.example/problems/`.

## Общие ожидания

- **Ошибки.** Любой отказ API — `application/problem+json` с `request_id`; клиент показывает этот код пользователю. Сообщение выбирается по `type`, а не по `detail`: `detail` пишется для разработчиков и по-английски. Отказ без тела `problem` (`502`/`504` от `nginx`, когда API остановлен) клиент показывает как «Сервер недоступен» с кнопкой повтора.
- **Повтор.** Кнопка повтора — только для отказов, где повтор может помочь: сеть, предел времени, `5xx`, `429`. При `409` и `422` повтор даст то же самое.
- **Расширяемые перечисления.** `BookingStatus`, `Species`, `HostStatus`, `Role`: новое значение не ломает экран. У остальных перечислений новое значение — нарушение контракта.
- **Время.** Даты передержки (`check_in`, `check_out`) — календарные дни, без часового пояса. `expires_at` и `requested_at` — моменты времени со смещением; клиент показывает их в часовом поясе пользователя.

## Добавлено по требованию потребителя

Найдено при попытке нарисовать макет на настоящих ответах. Все правки обратно совместимы: новые необязательные поля и исправление сервера под уже описанный контракт.

| Находка | Правка | Совместимо |
| --- | --- | --- |
| Объявление без имени хозяина: на стене висит «хозяин без имени» | `display_name` в `HostPublic` | Да: новое необязательное поле |
| Не видно, сколько мест свободно на выбранные даты: язычки объявления не на чем строить | `free_places` в элементах поиска (`HostSearchItem`) | Да |
| Список броней без хозяина: чтобы показать, у кого живёт питомец, нужен запрос профиля на каждую бронь | `host` (`display_name`, `district`, `price_per_night`) в `Booking` | Да |
| Сервер отдавал обобщённый `type` (`urn:pet-sitting:problem:409`), а описание обещает `capacity-exceeded`, `booking-state`, `invalid-credentials`, `email-taken` и другие. «Мест нет» и «бронь уже изменилась» для клиента были неразличимы | Сервер отдаёт обещанные `type`; `503` и `500` по-прежнему `urn:pet-sitting:problem:<код>` | Да: исправлен сервер, описание не менялось |

## Что потребитель не использует

Чтобы было видно, что можно менять, не задевая клиента:

- `POST /v1/hosts`, `POST /v1/hosts/{host_id}/photos` — профиль хоста в клиенте не заводится
- `GET /v1/host-verifications`, `POST /v1/host-verifications/{host_id}/decision` — экрана модератора нет
- `GET /v1/bookings?as=host`, `POST /v1/bookings/{booking_id}/decision` — экрана хоста нет
- `GET /v1/bookings/{booking_id}` — список уже несёт всё нужное
- `GET`/`POST /v1/bookings/{booking_id}/reports`, `POST /v1/bookings/{booking_id}/review`, `GET /v1/hosts/{host_id}/reviews`, `GET /v1/photos/{photo_id}` — помечены `x-planned`, в API их ещё нет
- Поля `photo_ids`, `owner_id`, `host_id` брони, `requested_at`, `pet.pet_id`, `pet.vaccinated_on`, `pet.notes` брони; параметр `status` списка броней; `limit` меньше 100
- Заголовок `Location` ответов `201`
