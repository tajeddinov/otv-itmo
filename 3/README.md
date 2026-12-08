# Docker Internals и Docker Swarm

Вариант 409659. [Технический отчёт](REPORT.md), [вывод команд](evidence/) и [исходный вариант](409659/).

Стенд запускался на macOS ARM64 в Docker Desktop. Нужны Docker Compose v2, Bash, Python 3 и доступ к реестрам образов и Alpine/PyPI для сборки. Пять Swarm-нод и демон для части A работают в отдельных привилегированных контейнерах. Внутренние Docker API доступны через Unix-сокеты. Вход в магазин с macOS доступен по `127.0.0.1:18081–18085`.

## Воспроизведение

Выполнить из корня лабораторной. Для вывода с кодом ошибки исходной команды включить `pipefail`.

```bash
set -o pipefail
mkdir -p evidence
bash scripts/bootstrap.sh 2>&1 | tee evidence/01-topology.txt
bash scripts/part-a.sh 2>&1 | tee evidence/02-internals.txt
```

Развернуть выданный стек и выполнить контрольные запросы из frontend. Файл `409659/stack.yml` взят из архива варианта. Образы для его тегов загружаются в каждый демон при подготовке стенда.

```bash
source scripts/lib.sh
node manager1 stack deploy --resolve-image never -c - shop < 409659/stack.yml
wait_replicas manager1 shop_frontend 3/3
wait_replicas manager1 shop_payment-processor 2/2
wait_replicas manager1 shop_redis 1/1
{
  node manager1 stack services shop
  node manager1 stack ps shop
  node manager1 network inspect shop_backend
} | tee evidence/03-original-stack.txt
bash scripts/segmentation.sh before 2>&1 | tee evidence/04-trap-before.txt
```

Применить сетевое исправление и проверить Swarm-сеть. `manager3` исключён правилами placement для frontend, поэтому его порт проверяет межнодовый routing mesh.

```bash
node manager1 stack deploy --resolve-image never -c - shop < stack.fixed.yml
wait_update manager1 shop_frontend completed
wait_update manager1 shop_payment-processor completed
bash scripts/segmentation.sh after 2>&1 | tee evidence/05-trap-after.txt
bash scripts/part-b.sh 2>&1 | tee evidence/06-swarm-network.txt
```

На этом стенде последовательно воспроизвести отказы и обновление. Первые два прогона запускают остановленные ноды обратно. Третий оставляет frontend на рабочем `v2` после rollback.

```bash
python3 scripts/part-c.py worker 2>&1 | tee evidence/07-worker.txt
python3 scripts/part-c.py manager 2>&1 | tee evidence/08-raft.txt
python3 scripts/part-c.py rolling 2>&1 | tee evidence/09-rolling-update.txt
```

Для остановки стенда с сохранением Raft и локальных образов во вложенных демонах выполнить `docker compose stop`. Для возобновления выполнить `docker compose start`.
