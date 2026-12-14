# Carsharing Microservices Platform

Платформа каршеринга, построенная на базе микросервисной архитектуры с гибридным взаимодействием: синхронные REST-вызовы между сервисами и асинхронный обмен событиями через брокер сообщений RabbitMQ.

---

## 1. Обзор проекта

Микросервисы системы:
- **`rental_service`** (порт `18001`) — Управление жизненным циклом аренды автомобилей, расчёт тарифов и публикация событий в RabbitMQ.
- **`booking_service`** (порт `18002`) — Управление автопарком, поиск доступных машин на карте и бронирование ТС пользователями.
- **`payment_service`** (порт `8003`) — Обработка событий завершения поездки, выставление счетов, проведение оплат и защита от дубликатов.
- **`telemetry_service`** (порт `8004`) — Сбор телеметрии (GPS-координаты, топливо, пробег, зажигание, ручной тормоз) и передача на карту.

---

### Аутентификация

Сервис аутентификации запускается через `docker compose up --build -d auth_service`.
Его Swagger доступен по адресу `http://127.0.0.1:8005/docs`.

| Маршрут | Назначение |
| --- | --- |
| `POST /api/auth/register` | Создать аккаунт. Тело содержит `email`, `full_name` и `password` длиной 12–128 символов. Повторный email возвращает 409. |
| `POST /api/auth/login` | Получить Bearer-токен по `email` и `password`. По умолчанию токен действует 3600 секунд. |
| `GET /api/auth/me` | Получить свой профиль по заголовку `Authorization: Bearer <token>`. |
| `GET /api/auth/me/eligibility` | Получить статус допуска по ВУ для текущего аккаунта. |

Для проверки допуска сервис выполняет `GET /api/users/{id}/license-status` по адресу
`LICENSE_SERVICE_URL`. Контракт ожидает JSON с полем `status` со значением
`pending`, `verified` или `rejected`. Ответ 404 означает отсутствие ВУ.
При недоступности сервиса ВУ эндпоинт допуска возвращает 503.

### Проверка водительского удостоверения

`docker compose up --build -d license_service` поднимает проверку ВУ вместе с
аутентификацией и их базами. Swagger проверки ВУ доступен по адресу
`http://127.0.0.1:8006/docs`.

| Маршрут | Назначение |
| --- | --- |
| `POST /api/licenses` | Добавить или заменить текущее ВУ. Тело содержит `series` из 4 цифр, `number` из 6 цифр и `expires_on` в формате `YYYY-MM-DD`. Ответ содержит ID документа и статус `pending`. |
| `POST /api/licenses/{id}/verify` | Запустить проверку своего ВУ. Действующий документ получает `verified`, просроченный — `rejected` с причиной `expired`. |
| `GET /api/users/{id}/license-status` | Внутренний запрос аутентификации. Возвращает текущий статус или 404 при отсутствии документа. |

Первые два маршрута принимают Bearer-токен аутентификации. Внутренний маршрут
требует заголовок `X-License-Status-Key` с общим для двух сервисов значением
`LICENSE_STATUS_KEY`. Локальный Compose задаёт учебное значение по умолчанию.

Учебная проверка использует заявленный срок действия. Серия и полный номер
используются для проверки формата, а PostgreSQL хранит срок действия, последние
четыре цифры и результат проверки. Сквозной сценарий запускается командой
`python deploy/smoke_license.py` после запуска сервисов.

### Отчётность о состоянии автомобиля

`docker compose up --build -d vehicle_condition_service` поднимает сервис,
его зависимости и локальное S3-хранилище MinIO. Swagger доступен на
`http://127.0.0.1:8007/docs`.

| Маршрут | Назначение |
| --- | --- |
| `POST /api/condition-reports/reference/{phase}/{reference_id}` | Создать отчёт. В `multipart/form-data` передаются от 1 до 5 файлов с именем поля `photos`. Принимаются JPEG и PNG до 5 МиБ каждый. |
| `GET /api/condition-reports/reference/{phase}/{reference_id}` | Найти свой отчёт по брони или аренде. |
| `GET /api/condition-reports/{id}` | Получить свой отчёт и метаданные фотографий. |
| `GET /api/condition-reports/{id}/photos/{photo_id}` | Скачать фотографию своего отчёта. |

Все маршруты требуют Bearer-токен аутентификации. Для `before` передаётся ID
активной непросроченной брони, для `after` — ID завершённой аренды. Сервис
получает владельца и машину из этих сервисов. Для каждой фазы и ссылки можно
загрузить один отчёт. PostgreSQL хранит метаданные, S3 — содержимое фото.
Сквозной сценарий после запуска сервисов проверяет `python deploy/smoke_condition.py`.

### Поддержка сервиса

`docker compose up --build -d support_service` поднимает поддержку, MongoDB,
аутентификацию и аренду. Swagger доступен по адресу `http://127.0.0.1:8008/docs`.

| Маршрут | Назначение |
| --- | --- |
| `POST /api/support/tickets` | Создать обращение. Передать `channel` (`chat` или `phone`), `category` (`general` или `accident`), `subject`, `description` и при необходимости `rental_id`. |
| `GET /api/support/tickets?offset=0&limit=20` | Получить список своих обращений от новых к старым. |
| `GET /api/support/tickets/{id}` | Посмотреть подробности обращения и сообщения. |
| `POST /api/support/tickets/{id}/messages` | Добавить сообщение с полем `text` в открытое обращение. |
| `POST /api/support/tickets/{id}/close` | Закрыть обращение. Повторный вызов возвращает то же закрытое обращение. |

Все маршруты требуют Bearer-токен, ресурсы доступны владельцу. Если передан
`rental_id`, сервис сверяет владельца аренды и получает идентификатор машины.
Канал `phone` регистрирует факт телефонного обращения. Учебный API хранит
обращения и сообщения в MongoDB. После запуска сквозной тест можно выполнить
командой `python deploy/smoke_support.py`.

## 2. Стек технологий

- **Язык программирования:** Python 3.12
- **Веб-фреймворк:** [FastAPI](https://fastapi.tiangolo.com/) + [Uvicorn](https://www.uvicorn.org/)
- **Базы данных:** PostgreSQL 17 (*Database-per-Service*: 4 изолированные БД)
- **ORM и драйвер:** SQLAlchemy 2.0 + Psycopg 3 (`psycopg[binary] >= 3.2`)
- **Миграции БД:** Alembic
- **Валидация и конфиг:** Pydantic v2 + `pydantic-settings`
- **Брокер сообщений:** RabbitMQ 4 (Management) + `aio-pika` 9 (AMQP 0-9-1)
- **HTTP-клиент:** HTTPX (синхронное межсервисное взаимодействие)
- **Контейнеризация:** Docker, Docker Compose
- **Тестирование:** Pytest 8, Unittest Mock, изолированные БД (tmpfs)
- **CI/CD:** GitHub Actions

---

## 3. Веб-интерфейсы и сетевые порты

### Интерактивная документация API (Swagger UI)
- **Аренда:** [http://127.0.0.1:18001/docs](http://127.0.0.1:18001/docs)
- **Поиск и бронирование:** [http://127.0.0.1:18002/docs](http://127.0.0.1:18002/docs)
- **Оплата и счета:** [http://127.0.0.1:8003/docs](http://127.0.0.1:8003/docs)
- **Телеметрия:** [http://127.0.0.1:8004/docs](http://127.0.0.1:8004/docs)

### Брокер сообщений RabbitMQ
- **Панель управления:** [http://127.0.0.1:15673](http://127.0.0.1:15673)
- **AMQP-порт:** `5673` (внутри docker-сети: `5672`)
- **Логин:** `carsharing`
- **Пароль:** `carsharing_password`

### Базы данных PostgreSQL (по умолчанию в Docker Compose)
| База данных | Порт хоста | Пользователь | Пароль |
| :--- | :---: | :--- | :--- |
| `rental_db` | `5433` | `rental_user` | `rental_password` |
| `booking_db` | `5435` | `booking_user` | `booking_password` |
| `payment_db` | `5434` | `payment_user` | `payment_password` |
| `telemetry_db` | `5436` | `telemetry_user` | `telemetry_password` |

---

## 4. Быстрый старт (Docker Compose)

> **Требования:** установленные [Docker](https://docs.docker.com/get-docker/) и Docker Compose.

```bash
# 1. Запуск всех сервисов (сборка образов и запуск в фоне)
docker compose up --build -d

# 2. Проверка статуса контейнеров
docker compose ps

# 3. Просмотр логов в реальном времени
docker compose logs -f
# или конкретного сервиса:
docker compose logs -f booking_service
docker compose logs -f telemetry_service

# 4. Проверка доступности всех 4 баз данных
python3 check_database.py

# 5. Приостановка контейнеров
docker compose stop

# 6. Полная остановка с удалением контейнеров и сетей
docker compose down

# 7. Полный сброс с удалением данных БД и очереди
docker compose down -v
```

---

## 5. Взаимодействие между сервисами

```
+-------------------+           REST (HTTPX)           +---------------------+
|  booking_service  | -------------------------------> |  telemetry_service  |
|   (порт 18002)    | <------------------------------- |     (порт 8004)     |
+-------------------+      актуальные координаты       +---------------------+
                                                                  |
                                                           данные с бортовых
                                                           систем авто

+-------------------+          AMQP (Direct)           +---------------------+
|  rental_service   | -------------------------------> |   payment_service   |
|   (порт 18001)    |         rental.finished          |     (порт 8003)     |
+-------------------+          через RabbitMQ          +---------------------+
```

1. **Синхронное взаимодействие (REST, HTTPX):**  
   При поиске доступных машин (`GET /api/cars/available`) `booking_service` синхронно запрашивает координаты и уровень топлива у `telemetry_service` (`GET /api/telemetry/cars`), формируя для клиента объект `CarWithCoordinates`.
2. **Асинхронное взаимодействие (AMQP, RabbitMQ):**  
   При завершении поездки (`POST /api/rentals/{id}/finish`) `rental_service` публикует персистентное событие `rental.finished` в exchange `ikbo-66_khomchenko_events`. Сервис `payment_service` слушает очередь `ikbo-66_khomchenko_payment`, выставляет счёт и защищает от дублирования оплат (идемпотентность по `rental_id`).

---

## 6. Тестирование

### А. Сквозной интеграционный тест (Smoke Test)
Проверяет взаимодействие всех 4 сервисов в реальном времени при запущенном `docker compose`:
1. Запись телеметрии (координаты, топливо).
2. Синхронный запрос карты в `booking_service`.
3. Бронирование и отмена бронирования.
4. Запуск аренды, пауза, возобновление и финиш.
5. Обработка события в RabbitMQ, выставление счёта и оплата.

```bash
python3 deploy/smoke_test.py
```

### Б. Комплексный прогон изолированных тестов (CI-скрипт)
Собирает тестовые образы, поднимает 4 БД PostgreSQL в tmpfs, накатывает миграции Alembic и запускает Unit + Integration тесты:
```bash
sh deploy/run_pr8.sh
```

### В. Пошаговый запуск тестов через `compose.tests.yaml`
```bash
# Сборка тестовых образов
docker compose -f compose.tests.yaml build

# Модульные тесты без БД
docker compose -f compose.tests.yaml run --rm --no-deps booking_tests python -m pytest tests/unit -v

# Запуск изолированных тестовых БД
docker compose -f compose.tests.yaml up -d --wait booking_test_db telemetry_test_db rental_test_db payment_test_db

# Интеграционные тесты (миграции + pytest)
docker compose -f compose.tests.yaml run --rm --no-deps booking_tests sh -c 'python -m alembic upgrade head && python -m pytest tests/integration -v'

# Очистка тестового окружения
docker compose -f compose.tests.yaml down -v
```

## 7. CI/CD и развёртывание на собственный сервер

Workflow `.github/workflows/ci-cd.yml` запускает тесты на `push` и
`pull_request` в `main`. После успешного CI при push в `main` он публикует
версии образов сервисов в Docker Hub, а затем обновляет для них тег `latest`.

На сервере скрипт `deploy/update.sh` загружает опубликованные образы и
перезапускает сервисы через `compose.server.yaml`. Однократный запуск
`python3 deploy/install_updater.py` добавляет cron-задачу, которая проверяет
образы каждые две минуты. Поэтому после успешной публикации изменения
автоматически доходят до сервера с этой задержкой.

Для настройки:

1. Добавьте GitHub Actions secret `DOCKERHUB_TOKEN` — токен Docker Hub с правом
   публикации. Имя пользователя Docker Hub задаётся в workflow (`khommv`).
2. Убедитесь, что на сервере репозиторий находится в `/home/khomch/carsharing`,
   установлен Docker Compose, настроен файл `.env.server`, и сервер может
   загружать опубликованные образы. Для закрытых Docker Hub-репозиториев
   выполните `docker login` на сервере.
3. От пользователя `khomch` один раз установите cron-задачу командой
   `python3 deploy/install_updater.py`. Скрипт сохраняет существующие
   cron-записи и запускает обновление от имени этого пользователя.

Секреты и настройки базы данных хранятся только в `.env.server` на сервере;
не добавляйте их в GitHub workflow или репозиторий.

### Мониторинг и централизованные логи

Все восемь FastAPI-сервисов публикуют метрики Prometheus по `/metrics`.
Стек Prometheus, Grafana, Loki и Grafana Alloy подключается отдельным Compose
файлом; на сервере задайте непредсказуемое значение `GRAFANA_ADMIN_PASSWORD`
в `.env.server`. Скрипт `deploy/update.sh` запускает и обновляет этот стек
вместе с приложением. Grafana доступна через уже существующий публичный порт
поддержки `8008` по адресу `/grafana/`. Nginx-прокси сохраняет доступ к
`support_service` по остальным маршрутам этого порта.

Alloy читает логи контейнеров приложений и БД через Docker API. Доступ к
`/var/run/docker.sock` фактически даёт привилегированный доступ к Docker-хосту,
поэтому не публикуйте Alloy наружу и запускайте конфигурацию только на
доверенном сервере. Логи хранятся в Loki до семи дней, метрики Prometheus —
до пятнадцати дней.

Пошаговая демонстрация практической работы 10, запросы метрик и логов,
а также команда полной проверки сбора данных находятся в
[observability/README.md](observability/README.md). Проверка выполняется и в CI:
она подтверждает поступление метрик в Prometheus и свежих логов каждого из
восьми сервисов в Loki, а не только наличие адреса `/metrics`.

---

## 8. Структура проекта

```text
Carsharing/
├── booking_service/      # Сервис поиска автопарка и бронирования (FastAPI, 18002)
├── telemetry_service/    # Сервис приёма и отдачи телеметрии авто (FastAPI, 8004)
├── rental_service/       # Сервис управления арендой машин (FastAPI, 18001)
├── payment_service/      # Сервис инвойсов и платежей (FastAPI, 8003)
├── deploy/               # Скрипты развёртывания, smoke-тестов и автоматизации
├── .github/workflows/    # Пайплайн GitHub Actions CI/CD
├── check_database.py     # Проверка подключения к базам данных
├── compose.server.yaml   # Конфигурация для боевого сервера (.env.server)
├── compose.tests.yaml    # Конфигурация для запуска изолированных тестов
├── docker-compose.yaml   # Основная конфигурация локальной разработки
├── requirements.txt      # Базовые зависимости проекта
└── README.md             # Документация проекта
```
