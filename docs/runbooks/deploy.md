# Развёртывание и откат Pet Sitting

## Проверочная среда

На стенде [API](https://api.pet-sitting.ru/version) работает с ENVIRONMENT=production.
Nginx принимает HTTPS и отправляет запросы на 127.0.0.1:8080.
Браузерный клиент допускается с `https://pet-sitting.ru`.
Docker Compose запускает API и worker из одного образа GHCR.
PostgreSQL 17, RabbitMQ 4.1 и Valkey 8.1 доступны внутри сети проекта.
У каждого хранилища свой том. Панели RabbitMQ и Mailpit нет.
Внешний SMTP пока не подключён, доставку писем на этом стенде не проверяли.

На сервере root устанавливает `compose.prod.yaml` в `/etc/petsitting/`,
а `scripts/deploy.sh` в `/usr/local/sbin/petsitting-deploy` с правами 0755.
При изменении этих файлов администратор обновляет серверные копии отдельно.
В `/etc/petsitting/stand.env` (root, 0600) хранятся JWT_SECRET,
POSTGRES_PASSWORD и RABBITMQ_PASSWORD. Пароли входят в URL, используйте hex.
Для почты задайте SMTP_HOST и SMTP_PORT доступного из worker SMTP-реле.
Пользователь petsitting запускает через sudo только установленный скрипт.
Секреты приложения GitHub Actions на сервер не пересылает.

## Запуск

Сохраните текущую метку из `curl -fsS https://api.pet-sitting.ru/version`.
Выберите метку sha- и семь строчных шестнадцатеричных цифр из сводки publish.

После появления workflow в main откройте Actions → Deploy Pet Sitting →
Run workflow, выберите main, укажите tag и migrate.
Для первого запуска нужен migrate=true. Workflow использует SSH_HOST,
SSH_PORT, SSH_USER, SSH_PRIVATE_KEY и STAND_URL. Публичный ключ сервера
закреплён в deploy.yml. При его замене сверьте новый ключ через консоль сервера.

Для ручного запуска в SSH-сеансе пользователя petsitting выполните:

```bash
sudo -n /usr/local/sbin/petsitting-deploy sha-e77af82 true
curl -fsS https://api.pet-sitting.ru/version
```

Скрипт использует локальный образ указанной версии или загружает его из GHCR.
Он сверяет APP_VERSION, ждёт готовности хранилищ, при migrate=true выполняет
alembic upgrade head, затем обновляет worker и API. Workflow проверяет
точное совпадение поля version с tag и значение production в поле environment.

## Откат

Проверьте совместимость прежнего кода с текущей схемой. Запустите предыдущую
метку с migrate=false. Это пропускает миграции и сохраняет схему и данные.

```bash
sudo -n /usr/local/sbin/petsitting-deploy sha-f7b46d7 false
curl -fsS https://api.pet-sitting.ru/version
```

18.12.2026 откат с sha-e77af82 на sha-f7b46d7 по SSH занял 10,46 с.
Интервал между последним успешным ответом старой версии и первым успешным
ответом новой составил 4,54 с. При возврате на sha-e77af82 без миграций
получили 10,48 с и 4,53 с соответственно. В каждом переходе 20 запросов
не прошли. Запросы к /version шли через HTTPS на локальный Nginx с паузой
150 мс между запросами. Это оценка простоя с учётом дискретности опроса.

Образ sha-f7b46d7 не опубликован в GHCR. На сервер загрузили артефакт
booking-image из [запуска CI](https://github.com/PinGBin74/Pet-sitting-/actions/runs/50107314517)
после сверки SHA-256 архива и APP_VERSION образа. После удаления локального
образа для повторения этого отката потребуется снова загрузить артефакт.

## Неполадки

- При ошибке pull проверьте метку и результат publish. Метка latest меняется.
- При коде 75 уже идёт развёртывание. Дождитесь окончания и проверьте /version.
- При ошибке миграции изучите вывод Alembic и состояние БД до повторного запуска.
- При 503 сравните ответы публичного /version и `http://127.0.0.1:8080/version`
  на сервере. Администратор может проверить контейнеры командой
  `docker ps -a --filter label=com.docker.compose.project=petsitting`
  и журнал API командой `docker logs --tail 50 petsitting-api-1`.
- При несовпадении версии проверьте upstream Nginx и метку контейнера API.
  Ошибка проверки останавливает workflow. Откат запускается вручную.
