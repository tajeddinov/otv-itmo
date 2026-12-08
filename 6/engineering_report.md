# Лабораторная работа №6. Cloud-to-Edge с OpenNebula и OpenRemote

**Студент** Рамиль Таджеддинов  
**ИСУ** 409659  
**Вариант C** Energy Grid & Threshold Alerting  
**Прогон** `10e7c7bcfa`, 30 ноября 2026 года, 18:37:05–18:37:12 UTC

## 1. Цель и конфигурация стенда

Развернуть локальную инфраструктуру Cloud-to-Edge, зарегистрировать хост в OpenNebula и проверить доставку показаний напряжения с LXD-узла в OpenRemote. При превышении персонального порога агент на Edge отправляет критическое событие, а OpenRemote выполняет серверное правило.

| Компонент | Фактическая конфигурация |
|---|---|
| Хост ноутбука | macOS на Apple Silicon |
| Виртуальная машина `otv-lab6` | Lima, Apple Virtualization, Ubuntu 24.04 ARM64, 3 vCPU, 6 ГиБ RAM |
| OpenNebula frontend | miniONE `--frontend` с SQLite, OpenNebula 7.4.1, API `http://127.0.0.1:2633/RPC2` внутри ВМ |
| Зарегистрированный хост OpenNebula | `edge-lxd-node-01`, ID `0`, кластер `default`, драйверы `lxc/lxc`, статус `2` (`on`) |
| LXD Edge | LXD 5.21.10, системный контейнер `edge-lxd-node-01`, Alpine 3.22 ARM64, `10.168.60.105` на `eth0`, `memory.max=4294967296` байт |
| Сервисы на Edge | Docker 28.3.3, Compose 2.36.2, OpenRemote Manager 1.35.0, PostgreSQL 17.11 с TimescaleDB, Keycloak, Mosquitto 2.0, Nginx |

OpenNebula опрашивал Ubuntu-хост, на котором запущен LXD. XML-RPC `one.hostpool.info` вернул `TOTAL_CPU=300` и `TOTAL_MEM=6053624` КиБ. Значение `RUNNING_VMS=0` относится к гостям, запущенным через планировщик OpenNebula. Состояние системного LXD-контейнера `Running` проверено командой `lxc list --format=json`. Оба результата сохранены в `topology_check.json`. Лимит 4 ГиБ на Edge входит в общий бюджет ВМ 6 ГиБ. [Практическая работа по подготовке стенда](https://learning.cosm-lab.science/moodle/mod/page/view.php?id=436) · [miniONE](https://github.com/OpenNebula/minione)

```mermaid
flowchart TB
    Mac[macOS] --> VM[Ubuntu 24.04 в Lima]
    VM --> ONE[OpenNebula frontend и XML-RPC]
    VM --> LXD[LXD Edge]
    ONE -->|Мониторинг хоста через LXC-драйвер| VM
    subgraph EDGE[edge-lxd-node-01]
        Sensor[Эмулятор напряжения]
        MQTT[Mosquitto]
        HTTP[Nginx HTTP 8080]
        OR[OpenRemote Manager и правило Groovy]
        PG[PostgreSQL и TimescaleDB]
        KC[Keycloak]
        Sensor -->|Алерты QoS 1 и телеметрия QoS 0| MQTT
        Sensor -->|REST PUT и GET| HTTP
        HTTP --> OR
        HTTP --> KC
        OR --> PG
    end
    LXD --> Sensor
    Mac -->|localhost 8080 через Lima и LXD proxy| HTTP
```

## 2. Развёртывание

В шаблоне Compose использован отдельный локальный брокер MQTT. Для ARM64 стек адаптирован под образы `openremote/manager:1.35.0`, `openremote/postgresql:latest-slim` и `openremote/keycloak:latest`. Nginx проксирует `/auth/` в Keycloak и остальные пути в Manager. Проверка `GET http://localhost:8080/manager/` с macOS вернула HTTP 200. PostgreSQL, Keycloak и Manager перешли в `healthy`, Mosquitto подтвердил приём публикаций. [Конфигурация OpenRemote 1.35.0](https://github.com/openremote/openremote/tree/1.35.0) · [Интерфейсы Manager API](https://docs.openremote.io/docs/next/user-guide/manager-apis/)

При запуске внутри LXD вложенные контейнеры не видели `memory.max` и `cpu.max` на собственном уровне. Общий лимит закреплён на LXD-узле. Размеры heap указаны явно для Keycloak и Manager, параметры тюнинга TimescaleDB заданы явно. Nginx и Mosquitto слушают loopback на Edge. Для локального прогона REST использован клиент Keycloak `openremote` с разрешённым direct grant. Учётные данные хранятся в локальном `.env`.

## 3. Порог и обработка событий

Персональный порог рассчитан на сетке от 70,0 до 85,0 В с шагом 0,1 В. Всего на сетке 151 значение.

```text
threshold_tenths = 700 + (409659 mod 151) = 847
threshold_volts  = 847 / 10 = 84.7
is_critical      = sample_tenths > threshold_tenths
```

Агент сравнивает целое число десятых долей вольта с `847`. При превышении он присваивает событию `CRITICAL`, выставляет `priority=highest` и пишет строку `[THRESHOLD_VIOLATION]` с идентификатором, измерением и порогом. Оба алерта отправляются через одну MQTT-сессию в `otv/409659/grid/alert` с QoS 1 до обработки очереди телеметрии. Исходные шесть показаний затем публикуются в `otv/409659/grid/telemetry` с QoS 0. Приоритет определяется порядком отправки, QoS 1 даёт подтверждение приёма брокером.

Для доставки в OpenRemote агент использует REST. Он записывает измерения в атрибут `voltage` объекта `Edge Grid 409659 10e7c7bcfa` (`45LTadqdQPctY9vFrspHrL`). После MQTT-публикации алертов агент по очереди записывает их уникальные маркеры `CRITICAL|<id>|<voltage>` в `alertStatus`. У этого атрибута задан `ruleState=true`. Активное серверное правило Groovy `Edge 409659 threshold 10e7c7bcfa` (ID `1013`) принимает новый критический маркер и записывает его в `ruleAck`. Ключ в памяти правил предотвращает повторную реакцию на текущий маркер. Агент проверяет `ruleAck` отдельным запросом `GET` после каждого критического события.

## 4. Результат сквозного теста

| Показание, В | Классификация Edge | Подтверждённый `voltage` в OpenRemote | Правило OpenRemote |
|---:|---|---:|---|
| 71,2 | NORMAL | 71,2 | — |
| 84,6 | NORMAL | 84,6 | — |
| 84,7 | NORMAL | 84,7 | — |
| 84,8 | CRITICAL | 84,8 | `ruleAck` для `10e7c7bcfa-4` |
| 91,5 | CRITICAL | 91,5 | `ruleAck` для `10e7c7bcfa-5` |
| 73,2 | NORMAL | 73,2 | — |

Подписчик получил 8 MQTT-сообщений. Первыми пришли оба алерта с QoS 1, затем 6 показаний с QoS 0. Пакет из двух алертов получил 2 `PUBACK` за **209,74 мс**, включая запуск MQTT-клиента. До чтения `ruleAck` после отправки статуса по HTTP прошло **2573,15 мс** для 84,8 В и **2994,94 мс** для 91,5 В. Эти два замера включают обработку правила и опрос API с интервалом 120 мс.

Фрагмент `edge_pipeline_metrics.log`

```text
2026-11-30T18:37:05.200+00:00 [THRESHOLD_VIOLATION] voltage=84.8 threshold=84.7 id=10e7c7bcfa-4 priority=highest pending_normal=6
2026-11-30T18:37:05.200+00:00 [THRESHOLD_VIOLATION] voltage=91.5 threshold=84.7 id=10e7c7bcfa-5 priority=highest pending_normal=6
2026-11-30T18:37:05.410+00:00 [MQTT_PUBACK] alerts=2 qos=1 batch_elapsed_ms=209.74
2026-11-30T18:37:07.983+00:00 [RULE_ACK] id=10e7c7bcfa-4 http=200 rule_readback_ms=2573.15
2026-11-30T18:37:10.978+00:00 [RULE_ACK] id=10e7c7bcfa-5 http=200 rule_readback_ms=2994.94
2026-11-30T18:37:11.015+00:00 [TELEMETRY] id=10e7c7bcfa-3 voltage=84.7 status=NORMAL http=200 readback=84.7
2026-11-30T18:37:12.046+00:00 END edge_run=10e7c7bcfa telemetry=6 alerts=2 rule_ack=2
```

В `openremote_ingest_report.json` сохранены значения, прочитанные из OpenRemote, серверные метки времени, данные правила и сообщения подписчика. После последней записи `voltage=73.2`, а `ruleAck` содержит маркер последнего критического показания 91,5 В. Все шесть измерений дошли до платформы, оба превышения обработаны правилом. Граничное значение 84,7 В подтвердило условие строгого превышения.
