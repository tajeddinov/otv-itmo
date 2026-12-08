# Управление ресурсами и QoS в MicroShift

Стенд рассчитан на Docker Desktop ARM64 с cgroups v2, доступными CPU 2 и 3 и 5 ГиБ RAM для узла. Для первого запуска предусмотрите около 20 ГиБ свободного места под MINC и распакованные в VFS образы. Нужны Bash, Python 3, `kubectl` и доступ к образам Quay, Docker Hub и пакетам Alpine. Kubernetes API стенда слушает `127.0.0.1:6443`.

```bash
bash scripts/up.sh
python3 -u scripts/run.py > .local/experiment-raw.log 2>&1
```

Первый скрипт запускает образ MINC, настраивает VFS и runc для CRI-O, создаёт три Pod и подготавливает инструменты измерения. Второй по очереди проводит baseline, CPU stress и CPU + RAM stress, записывает журнал и `.local/experiment-data.json`. Kubeconfig создаётся в `.local/`.

Для остановки используйте `docker stop otv-lab5-minc`. Результаты исходного прогона сохранены в журнале и JSON. [Инженерный отчёт](engineering_report.md) · [Журнал](execution_metrics.log) · [Метрики](qos_performance_report.json)
