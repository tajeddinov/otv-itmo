# ОТВ · лабораторные работы

ИТМО · вариант 409659.

| № | Что сделали | Технологии | Отчёт и запуск |
|---|---|---|---|
| 1 | Сравнили TCP loopback и накладные расходы на macOS, в ВМ и в контейнере. В Hard Track измерили CPU throttling и вошли в namespaces контейнера. | QEMU/HVF, Rocky Linux, Docker Compose, `iperf3`, `strace`, Instruments, cgroups v2, eBPF, `nsenter` | [Отчёт](1/REPORT.md) · [Запуск](1/README.md#запуск) |
| 2 | Расследовали HTTP 5xx по трейсам, логам и метрикам. Исправили исчерпание пула PostgreSQL и расхождение во времени логов. | Node.js, PostgreSQL, Redis, OpenTelemetry, Jaeger, Filebeat, Elasticsearch, Kibana, Prometheus, cAdvisor | [Отчёт](2/report.md) · [Запуск](2/README.md#воспроизведение) |
| 3 | Исследовали namespaces, cgroups, overlay2 и NAT. На пяти нодах проверили межнодовую сеть, отказ worker и лидера, rolling update и rollback. | Docker-in-Docker, Docker Swarm, Raft, VXLAN, IPVS, `iptables`, `tcpdump`, Flask, Redis | [Отчёт](3/REPORT.md) · [Запуск](3/README.md#воспроизведение) |
| 4 | Воспроизвели каскадные рестарты при отказе зависимости. Разнесли startup, liveness и readiness и проверили снятие и возврат подов в трафик. | Kubernetes, k3s, k3d, `kubectl`, EndpointSlice, BusyBox, Nginx | [Отчёт](4/engineering_report.md) · [Запуск](4/README.md) |
| 5 | Сравнили Guaranteed, Burstable и BestEffort под CPU- и RAM-нагрузкой. Замерили троттлинг и PSI. | MicroShift/MINC, CRI-O, runc, cgroups v2, `stress-ng`, Python | [Отчёт](5/engineering_report.md) · [Запуск](5/README.md) |
| 6 | Развернули LXD Edge и OpenRemote. Доставили показания датчика и подтвердили серверное правило для превышений порога 84,7 В. | Lima, OpenNebula/miniONE, LXD, OpenRemote, Docker Compose, MQTT/Mosquitto, Keycloak, TimescaleDB, REST, Groovy | [Отчёт](6/engineering_report.md) · [Запуск](6/README.md) |

Инструкции начинаются из каталога соответствующей работы. Образы и инструменты загружаются при подготовке стенда. ISO, диски QEMU, kubeconfig и новые замеры сохраняются в `.local/`. Пароль IoT-стека создаётся внутри Edge-контейнера. Стенды рассчитаны на запуск по очереди на одном ноутбуке.
