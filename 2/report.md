# Отчёт по ЛР2. Корреляция трёх источников

Студент — Таджеддинов Рамиль Эмильевич, ИСУ 409659, группа OTV1.  
Стек — ELK, Prometheus и Jaeger.

Все времена в отчёте указаны в UTC. На скриншотах Jaeger и Kibana используется московское время.

## 0. Стенд

Стенд запущен на macOS с Apple Silicon через Docker Compose. Проверка окружения от 20 ноября 2026 года в 13:48:26 UTC завершилась сообщением «ИТОГ: окружение готово». Docker 29.9.3, Compose 5.7.1, архитектура контейнеров aarch64, память для Docker — 7933 МиБ, `vm.max_map_count=262144`. Все шесть портов стенда были свободны. [Полный вывод preflight](evidence/preflight.txt)

При первом запуске PostgreSQL создал БД `shop`. Сразу после этого запуск `00-init.sh` завершился ошибкой `/bin/bash: bad interpreter: Permission denied`. При перезапуске PostgreSQL увидел уже созданный каталог данных и пропустил инициализацию. Проверка готовности показала `healthy`, поскольку сервер принимал подключения. Запрос к `orders` вернул `relation "orders" does not exist`. [Журнал запуска PostgreSQL](evidence/postgres-start.log)

Схему и начальные данные загрузил вручную тем же SQL-файлом, который использует стенд:

```bash
docker compose exec -T postgres sh -c '
  exec psql -X -v ON_ERROR_STOP=1 --single-transaction \
    -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
    -v rows="$DB_ROWS" -v users="$USERS" -f -
' < config/db/init.sql
docker compose exec -T postgres psql -X -U app -d shop \
  -c 'SELECT count(*) FROM orders'
```

Запрос вернул **20 000 строк**. Перед нагрузкой сохранил дамп данных таблицы `orders` и последовательности `orders_id_seq`. Дамп использован для восстановления исходного состояния перед повторным прогоном.

## 1. Источники

В успешном `POST /api/checkout` участвуют три сервиса. `gateway` отправляет запрос в `orders`, тот создаёт заказ в PostgreSQL и передаёт оплату в `payments`. После оплаты `orders` меняет статус заказа, а `gateway` возвращает HTTP 201.

| Источник | Запрос | Результат |
| --- | --- | --- |
| Jaeger | Сервис `gateway`, тег `http.status_code=503`, операция `POST /api/checkout`, Trace ID `2bdedfb7dc531def4070c36ff52bf8d2` | Трейс длился 2,01 с. Спан `orders → pg-pool.connect` занял около 2 с и завершился ошибкой `timeout exceeded when trying to connect`. Обработчик остановился до выполнения SQL: в трейсе отсутствует `INSERT`. [Трейс](screenshots/01-jaeger-checkout-timeout.png) |
| Kibana Discover | `trace_id : "2bdedfb7dc531def4070c36ff52bf8d2"` в `app-logs` | `orders` записал `db connection acquire timeout` в 13:58:26.714 UTC. В 13:58:26.716 UTC `gateway` записал HTTP 503 и длительность 2005 мс. У документов общий `request_id` `09cf2098-a73e-4dc5-8e3e-9fb6665c9c03`. [Логи запроса](screenshots/02-kibana-checkout-503.png) |
| Prometheus | `{job="orders",__name__=~"db_pool_max\|db_pool_in_use\|db_pool_waiting"}` за 13:55–13:59 UTC | При всплеске заняты все 6 соединений, очередь достигает 115 запросов. [График](screenshots/03-prometheus-orders-pool.png) · [Значения в пике](screenshots/04-prometheus-pool-peak.png) |

Для оценки влияния на пользователей в Discover за окно прогона применил KQL:

```text
service : "gateway" and message : "request" and status >= 500 and status < 600
```

Получилось **2707 HTTP 5xx**. По тому же фильтру сгруппировал записи Elasticsearch по `user_id` и получил **120 уникальных пользователей**. Сумма записей по группам совпала с общим числом ошибок. [Первые ошибки в Discover](screenshots/05-kibana-first-5xx.png) · [Запросы и результаты корреляции](evidence/before-analysis.json)

Три ID HTTP 503 с совпадающей ошибкой в логах `orders` указаны в [evidence.json](evidence.json). Развёрнутый трейс Jaeger сохранён для `2bdedfb7dc531def4070c36ff52bf8d2`. Два других ID подтверждены парными записями `orders` и `gateway`.

## 2. Timeline

| Время UTC, 20 ноября 2026 | Слой и источник | Событие и запрос |
| --- | --- | --- |
| 13:56:25.920 | Ресурсы [metric] | На первом замере с положительной очередью `db_pool_in_use=6`, `db_pool_max=6`, `db_pool_waiting=4`. Серии пула выбраны с `job="orders"`. |
| 13:56:30.359 | Пользователи [log] | Первый HTTP 503, `POST /api/checkout` пользователя 63. KQL по ответам 5xx `gateway`, сортировка по `@timestamp` по возрастанию. |
| 13:57:50.922 | Ресурсы [metric] | Очередь достигла 115 запросов при 6 занятых соединениях из 6. PromQL `max_over_time(db_pool_waiting{job="orders"}[154s] @ 1795183110)` дал максимум 115 за окно прогона. |
| 13:58:24.710–13:58:26.716 | ПО [trace] [log] | Трейс `2bdedfb7dc531def4070c36ff52bf8d2` начинается в `gateway`. Почти всё время занимает `pg-pool.connect` в `orders`. Ошибка получения соединения появляется в логе `orders`, затем клиенту возвращается 503. Поиск по общему `trace_id`. |

Причина — насыщение пула PostgreSQL в `orders`. В обработчике checkout соединение остаётся занятым между `BEGIN` и `COMMIT`, в том числе во время 500 мс антифрод-проверки. При пуле из шести соединений одна эта задержка ограничивает оформление примерно 12 заказами в секунду. Во время всплеска приходило около 20 checkout в секунду (45% от 44 запросов/с), плюс другие операции с БД. Запросы на получение соединения выстраивались в очередь. По истечении 2000 мс ожидания `orders` возвращал 503.

## 3. Расхождения между источниками

В Discover выполнил `trace_id : "4e3943daf1b1c30791f5fc5c145198e8"` и расширил время поиска до 19:30 UTC. У всех записей один `request_id` `87d83f93-5eca-44fa-b802-cfb94fa24ebb`.

| Событие | `@timestamp` в Elasticsearch, UTC |
| --- | --- |
| `orders: order paid` | 13:55:56.927 |
| `gateway: HTTP 201` | 13:55:56.928 |
| `payments: charge processed` | 19:25:56.921 |

Разница между `payments` и `orders: order paid` составила **19 799,994 с**, то есть около **5 ч 30 мин**. В исходном документе `payments` значение `ts` было `2026-11-20T19:25:56.921` без указания пояса. Сервис работал в `Asia/Kolkata` и использовал режим `local_naive`. Фильтр `timestamp` в конфигурации Filebeat (`config/filebeat.yml`) разбирал такую строку как UTC и записывал `@timestamp=2026-11-20T19:25:56.921Z`. В узком окне расследования записи об оплате оказывались за пределами интервала. [Сопоставление по Trace ID](screenshots/06-kibana-payment-time-offset.png) · [Документ payments](screenshots/07-kibana-payment-timestamp-json.png)

## 4. Исправление

В `.env` изменил два параметра:

| Параметр | Было | Стало | Причина изменения |
| --- | --- | --- | --- |
| `ORDERS_DB_POOL_MAX` | `6` | `32` | Повысить ёмкость пула, чтобы покрыть параллельные checkout и чтения из БД на том же всплеске. |
| `PAYMENTS_LOG_TIME_MODE` | `local_naive` | `utc_iso` | Записывать исходное время события с явным UTC-суффиксом `Z`. |

Применил параметры через `bash scripts/up.sh` и проверил значения в контейнерах `orders` и `payments`. Восстановил исходные 20 000 заказов и значение последовательности ID из дампа, обновил статистику таблицы и очистил Redis стенда. Затем выполнил `bash scripts/run_incident.sh --phase after`. Генератор повторил прогрев и использовал прежний профиль: 323 запроса при 11 запросах/с, 4092 при 44 запросах/с и 303 при 11 запросах/с.

| Метрика | Before | After |
| --- | ---: | ---: |
| Запросы | 4718 | 4718 |
| Ошибки генератора | 2707 (57,38%) | 0 (0%) |
| Пострадавшие пользователи | 120 | 0 |
| p95, мс | 4312 | 710 |
| Предел пула | 6 | 32 |
| Пик занятых соединений | 6 | 16 |
| Пик ожидающих соединение | 115 | 0 |

У обоих прогонов `seed_tag=cf0a1d63fc63992f`. Подписи и число запросов подтверждены. `after` шёл с 21:54:32 до 21:57:02 UTC 20 ноября 2026 года. p95 снизился на **83,5%**, очередь осталась нулевой во всех 30 отсчётах Prometheus за окно прогона. [Результат before](evidence/loadgen_result.json) · [Результат after](evidence/loadgen_after.json) · [Сводка метрик и корреляция после исправления](evidence/after-analysis.json) · [График пула после исправления](screenshots/10-after-prometheus-pool.png)

Контрольный checkout `002ae074d24be22f37db43cbce540e57` завершился HTTP 201. Спан HTTP-обработчика `gateway` занял 683,432 мс. В трейсе есть `pg.query:INSERT shop` и спан `payments → POST /charge`, завершившийся в **21:56:49.829 UTC**. Строка `payments: charge processed` имеет `ts` и `@timestamp`, равные **`2026-11-20T21:56:49.828Z`**. Разница между логом и окончанием спана составила около **1,77 мс**. [Трейс after](evidence/after-checkout-trace.json) · [Jaeger](screenshots/08-after-jaeger-checkout.png) · [Kibana](screenshots/09-after-kibana-payment-time.png)

## 5. Выводы

При исходном размере пула всплеск нагрузки заполнил все шесть соединений. Таймаут получения соединения в `orders` привёл к HTTP 503, что подтвердили трейс, логи и метрики. После увеличения пула и нормализации времени логов тот же профиль прошёл без ошибок, очередь исчезла, а логи оплаты снова совпали по времени с трейсом.

Инцидент можно выявлять раньше по сочетанию двух условий: `db_pool_waiting > 0` и `db_pool_in_use >= db_pool_max` у `orders` несколько отсчётов подряд. Для разбора следует сохранять общий `trace_id` в логах и валидировать, что каждый сервис пишет UTC с явным часовым поясом.
