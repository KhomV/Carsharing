# Практическая работа 10 Наблюдаемость Carsharing

Из трёх направлений методички реализованы **мониторинг метрик** и
**централизованное логирование** для всех восьми микросервисов.
Распределённая трассировка в выбранный объём работы не входит.

## Как устроен сбор данных

```mermaid
flowchart LR
    Prometheus -->|GET /metrics каждые 15 секунд| Apps[Восемь FastAPI сервисов]
    Apps -->|Счётчики и гистограммы| Prometheus
    Apps -->|stdout и stderr контейнеров| Docker[Docker API]
    Docker --> Alloy
    Alloy -->|Отправка логов| Loki
    Prometheus --> Grafana
    Loki --> Grafana
    Browser[Браузер] -->|8008/grafana/| Nginx
    Nginx --> Grafana
    Nginx -->|Остальные маршруты 8008| Support[Сервис поддержки]
```

В каждом сервисе `app/metrics.py` подключает HTTP middleware и маршрут `/metrics`.
Счётчик `http_requests_total` хранит число запросов по сервису, HTTP-методу,
шаблону пути и коду ответа. Гистограмма `http_request_duration_seconds`
измеряет длительность запросов. Вместо конкретных UUID используются шаблоны,
например `/api/rentals/{rental_id}`, чтобы число временных рядов не росло
с каждой новой арендой. Запросы самого Prometheus к `/metrics` не учитываются.

Alloy читает стандартные Docker-логи приложений, баз и брокера, добавляет метки
`job="carsharing"` и `service`, затем отправляет записи в Loki. Это централизует
существующие журналы; формат каждой записи остаётся форматом исходного приложения.

| Файл | Назначение |
| --- | --- |
| `compose.observability.yaml` | Запуск Prometheus, Loki, Alloy, Grafana и Nginx |
| `observability/prometheus.yml` | Восемь целей сбора, интервал 15 секунд |
| `observability/alloy.alloy` | Выбор контейнеров проекта, метки и отправка логов |
| `observability/loki.yml` | Локальное хранилище и срок хранения логов 7 дней |
| `observability/grafana/provisioning/` | Автоматическое подключение Prometheus, Loki и дашборда |
| `observability/grafana/dashboards/carsharing-overview.json` | Графики HTTP-нагрузки, ошибок, p95, доступности и панель логов |
| `deploy/nginx-grafana.conf` | Доступ к Grafana по `/grafana/` и поддержке по прежним маршрутам |
| `deploy/check_observability.py` | Сквозная проверка сбора данных от всех восьми приложений |

Метрики Prometheus хранятся 15 дней. Данные Prometheus, Loki, Alloy и Grafana
находятся в отдельных именованных томах, которые сохраняются при обычном перезапуске.

## Открытие Grafana

На домашнем сервере:

- в локальной сети: `http://192.168.0.36:8008/grafana/`;
- через интернет при действующем пробросе TCP `8008 → 192.168.0.36:8008`:
  `http://77.51.177.123:8008/grafana/`;
- логин: `admin`; первоначальный пароль задан переменной
  `GRAFANA_ADMIN_PASSWORD` в серверном `.env.server`.

Если пароль изменён через интерфейс Grafana, используется новый пароль:
изменение переменной окружения не сбрасывает пароль в уже созданной базе Grafana.

В меню Dashboards откройте **Carsharing — обзор сервисов**. Прямая ссылка:
`http://192.168.0.36:8008/grafana/d/carsharing-overview`.
Для просмотра логов также можно использовать Explore и источник **Loki**.

Промежуточные компоненты Prometheus, Loki и Alloy не публикуют порты на хост.
Отдельные пробросы `9090`, `3100`, `12345` и `3000` для работы этого интерфейса не нужны.

## Запуск

Для локальной разработки задайте `GRAFANA_ADMIN_PASSWORD` в корневом `.env`
или окружении терминала, затем выполните из корня проекта:

```bash
docker compose -f docker-compose.yaml -f compose.observability.yaml up --build -d --wait --wait-timeout 300
```

Grafana будет доступна по `http://127.0.0.1:8008/grafana/`, а Swagger поддержки —
по `http://127.0.0.1:8008/docs`. Оба Compose-файла нужны вместе: порт поддержки
публикует `edge_proxy` из конфигурации наблюдаемости.

На настроенном домашнем сервере:

```bash
cd /home/khomch/carsharing
docker compose --env-file .env.server -f compose.server.yaml -f compose.observability.yaml up -d --no-build --wait --wait-timeout 300
```

`deploy/update.sh` уже включает `compose.observability.yaml` и обновляет
компоненты наблюдаемости вместе с приложениями.

## Что показать при защите

1. Откройте дашборд Grafana. Для восьми целей Prometheus должно быть `up = 1`.
2. Откройте Swagger одного из сервисов и выполните запрос. Для демонстрации
   ответа 404 можно запросить несуществующий UUID, не изменяя рабочие данные.
3. Подождите один-два интервала опроса, примерно 15–30 секунд. На дашборде
   появятся запросы и длительность. Для `rate(...[5m])` нужны как минимум два
   измерения; пустой график сразу после запуска ещё не означает ошибку.
4. В Explore выберите Loki и найдите записи этого сервиса по запросу ниже.
5. Выполните сквозную проверку и покажите итоговые строки `PASS`.

Полезные запросы Prometheus:

```promql
# Доступность восьми приложений
up{job="carsharing-services"}

# Общее число запросов по сервисам
sum by (service) (http_requests_total)

# Интенсивность запросов в секунду
sum by (service) (rate(http_requests_total[5m]))

# Количество ответов 4xx и 5xx
sum by (service, status) (http_requests_total{status=~"[45].."})

# p95 длительности ответа в секундах
histogram_quantile(0.95, sum by (service, le) (rate(http_request_duration_seconds_bucket[5m])))
```

Запросы Loki в Explore:

```logql
{job="carsharing", service="rental_service"}
{job="carsharing", service="support_service"} |= "404"
{job="carsharing"} |= "observability-check-"
```

Если записей нет, проверьте выбранный интервал времени. Источник Loki содержит
логи всего проекта, а фильтр `service` позволяет выбрать конкретное приложение.

## Проверка сбора данных

Команда для сервера, выполнять из корня проекта в Linux:

```bash
docker compose --env-file .env.server -f compose.server.yaml -f compose.observability.yaml exec -T auth_service python - < deploy/check_observability.py
```

Для локального запуска замените `--env-file .env.server -f compose.server.yaml`
на `-f docker-compose.yaml`. Скрипт запускается внутри сети Compose, поскольку
Prometheus и Loki намеренно не имеют опубликованных портов.

Проверка отправляет каждому приложению GET `/openapi.json` со случайной
несекретной меткой в query string. Она подтверждает:

- наличие счётчика и гистограммы у каждого приложения;
- состояние UP всех восьми целей и сохранение метрик в Prometheus;
- поступление свежих записей с этой меткой от всех восьми приложений в Loki;
- работоспособность HTTP API и базы Grafana.

Учётные записи, брони, аренды, платежи и фотографии при этой проверке не меняются.
При запуске холодного окружения скрипт ожидает готовности компонентов.
Та же проверка добавлена в GitHub Actions после запуска полной системы.
