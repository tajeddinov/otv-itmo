# Лабораторная работа №5. Управление ресурсами и QoS в MicroShift

Таджеддинов Рамиль Эмильевич · ИСУ 409659 · вариант А «CPU Starvation & CFS Throttling Analysis»

## 1. Стенд и конфигурация

Стенд запущен локально на macOS ARM64 в Docker Desktop. Использован MINC 0.2.0 на базе образа `quay.io/minc-org/minc:4.19.0-okd-scos.17-arm64`. Версии Kubernetes и CRI-O на узле — `v1.32.8` и `1.32.8` соответственно. Для эксперимента Docker ограничил эффективный cpuset узла ядрами `2-3` и память размером 5 ГиБ, swap для контейнера отключён. Родительский `cpu.max=max 100000` означает отсутствие CFS-квоты на весь узел. Измерения выполнялись в отдельном namespace `qos-lab` с локальным kubeconfig. [Документация MINC](https://github.com/minc-org/minc)

На первом запуске LinuxKit `7.0.14-linuxkit` возвращал `exec: invalid argument` при старте системных контейнеров с overlay, и узел оставался `NotReady`. Перенос graphroot на том ext4 сам по себе не устранил сбой. Контрольный BusyBox на VFS запустился на том же узле. Для CRI-O этого стенда выбраны отдельный VFS graphroot и OCI runtime runc. После этого `kube-kindnet` и `kube-proxy` вышли в Running, а `kubectl get nodes` подтвердил Ready. В журнале сохранены выводы диагностики и конфигурация стенда. [Журнал эксперимента](execution_metrics.log)

| Pod | QoS по данным API | CPU request / limit | RAM request / limit | `cpu.max` | `cpu.weight` |
| --- | --- | --- | --- | --- | --- | ---: |
| `qos-guaranteed-pod` | Guaranteed | 400m / 400m | 256 МиБ / 256 МиБ | `40000 100000` | 16 |
| `qos-burstable-pod` | Burstable | 150m / 600m | 128 МиБ / 256 МиБ | `60000 100000` | 6 |
| `qos-besteffort-pod` | BestEffort | секция отсутствует | секция отсутствует | `max 100000` | 1 |

`40000 100000` задаёт до 40 мс CPU за период 100 мс. `60000 100000` задаёт до 60 мс за тот же период. Request учитывается при размещении Pod и влияет на вес планирования при конкуренции. Дробный request Guaranteed не даёт эксклюзивного ядра. BestEffort может занимать свободный CPU, а при конкуренции получает наименьший вес в этом стенде. [Ресурсы контейнеров](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/) · [Классы QoS](https://kubernetes.io/docs/concepts/workloads/pods/pod-qos/)

## 2. Методика

`qos_manifests.yaml` содержит три Pod и ConfigMap с вычислительным скриптом. Политика `restartPolicy: Never` позволяет сохранить причину завершения контейнера в случае ошибки или OOM. Манифест проверен через `--dry-run=server`, затем применён. У всех трёх pod получены состояние Running и ожидаемый `status.qosClass`.

```bash
export KUBECONFIG="$PWD/.local/kubeconfig"
kubectl get nodes
kubectl -n qos-lab apply --dry-run=server -f qos_manifests.yaml
kubectl -n qos-lab apply -f qos_manifests.yaml
kubectl -n qos-lab wait --for=condition=Ready pod -l app=qos-benchmark
kubectl -n qos-lab get pods -o wide
kubectl -n qos-lab describe pods -l app=qos-benchmark
kubectl -n qos-lab get events --sort-by=.lastTimestamp
```

В каждый Pod передано одинаковое время старта через `kubectl exec`. Один Python-процесс выполнял последовательные задачи по 1 500 000 целочисленных итераций с одинаковой контрольной суммой. Метрики на pod включают число задач в секунду, среднее и p95 времени задачи, разницу cgroup v2 `cpu.stat`, изменения `memory.events` и максимальный наблюдённый `memory.current`. Каждая попытка заканчивала уже начатую задачу. Для скорости делителем служило фактическое время этой попытки. Наблюдение узла включало счётчик потреблённого CPU, PSI CPU и памяти и потребление памяти примерно каждые 2 с. В итоговом прогоне один процесс снимал эти метрики внутри Linux-узла. Пилотные опросы через отдельный `docker exec` были исключены из сравнения из-за задержек под нагрузкой.

| Прогон | Номинальное окно задач | Дополнительная нагрузка |
| --- | ---: | --- |
| Baseline | 30 с | Три вычислительных Pod |
| CPU | 35 с | Те же Pod и `stress-ng --cpu 4 --cpu-method int64` |
| CPU + RAM | 35 с | Тот же CPU stress, плюс `--vm 1 --vm-bytes 1024M --vm-keep` |

`stress-ng` 0.18.08 запускался через `docker exec microshift` внутри ограниченного Linux-узла, вне Kubernetes Pod, с таймером и `--metrics-brief`. Один и тот же вычислительный скрипт использовался во всех фазах. Давление на CPU оценено через прирост `cpu.pressure some total` за время наблюдения и среднее число занятых ядер. Значение около 2 означает насыщение cpuset. CFS-троттлинг определён по приросту `nr_throttled` и `throttled_usec` каждого контейнера. Давление памяти и состояние NodeCondition `MemoryPressure` учитываются отдельно.

## 3. Измерения

| Фаза | QoS | Задач | Задач/с | Среднее, мс | p95, мс | Троттлинг, Δ периодов с ограничением / Δ всех CFS-периодов | Δ throttled_usec, с |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | Guaranteed | 160 | 5,32 | 187,8 | 210,4 | 300/301 | 9,998 |
| CPU | Guaranteed | 190 | 5,40 | 184,9 | 201,7 | 351/352 | 19,437 |
| CPU + RAM | Guaranteed | 186 | 5,29 | 188,5 | 234,9 | 351/352 | 18,915 |
| Baseline | Burstable | 238 | 7,91 | 126,2 | 154,6 | 144/301 | 0,093 |
| CPU | Burstable | 290 | 8,26 | 120,8 | 152,7 | 350/351 | 11,680 |
| CPU + RAM | Burstable | 280 | 8,00 | 124,7 | 155,1 | 338/350 | 1,161 |
| Baseline | BestEffort | 377 | 12,56 | 79,4 | 101,7 | 0/0 | 0,000 |
| CPU | BestEffort | 276 | 7,86 | 127,0 | 162,3 | 0/0 | 0,000 |
| CPU + RAM | BestEffort | 200 | 5,71 | 174,5 | 413,0 | 0/0 | 0,000 |

Столбец с временем троттлинга показывает прирост счётчика, пересчитанный в секунды. У BestEffort значение `0/0` означает, что у контейнера нет CFS-периодов с установленной квотой. Отношение периодов отражает частоту применения квоты. Оно не измеряет долю потерянного процессорного времени. [Сырые данные](execution_metrics.log) · [JSON с метриками](qos_performance_report.json)

| Фаза | Средний CPU, ядер | Макс. PSI CPU some avg10, % | Пик памяти узла, ГиБ | Пик anon, МиБ | PSI памяти some за окно, % |
| --- | ---: | ---: | ---: | ---: | ---: |
| Baseline | 1,99 | 50,5 | 3,55 | 663 | 0,00 |
| CPU | 2,00 | 98,1 | 3,56 | 670 | 0,00 |
| CPU + RAM | 1,99 | 98,7 | 4,61 | 1865 | 0,00 |

CPU уже был почти насыщен тремя вычислительными Pod в Baseline. Четыре внешних CPU-воркера создали дополнительную очередь планирования. Под CPU-нагрузкой изменение скорости относительно Baseline составило **1,6%** у Guaranteed, **4,5%** у Burstable и **-37,5%** у BestEffort. При совместной нагрузке изменения составили **-0,5%**, **1,1%** и **-54,5%** соответственно. Guaranteed сохранил большую долю исходной скорости, чем BestEffort. Абсолютная скорость Guaranteed менялась под конкуренцией.

Пик анонимной памяти вырос с **663 до 1865 МиБ** при запуске VM-воркера. Показатель `memory.current` включает также кэш страниц. Его пик не равен объёму анонимных выделений. Для интервальных показателей узла использованы монотонные часы Linux из того же процесса-сборщика, а `avg10` читается как готовая метрика PSI ядра Linux.

## 4. Выживаемость и выводы

После всех трёх фаз все три Pod остались `1/1 Running` с теми же UID, нулём рестартов и без `OOMKilled` или `Evicted`. Итоговый `MemoryPressure=False`. В журнале событий namespace и событиях Node нет вытеснений или признаков переключения в `MemoryPressure` во время опыта. Нагрузка на CPU подтверждается PSI. В Kubernetes отдельного NodeCondition `CPUPressure` нет. [Журнал эксперимента](execution_metrics.log) · [Вытеснение при давлении на узел](https://kubernetes.io/docs/concepts/scheduling-eviction/node-pressure-eviction/)

Guaranteed и Burstable оба получили CFS-троттлинг при исчерпании их квот. Guaranteed ограничен 400m даже при доступном CPU. Burstable использовал более высокий потолок 600m, поэтому в отдельных фазах завершал больше задач в секунду несмотря на меньший request. У BestEffort `cpu.max=max`, `cpu.weight=1` и нулевой прирост троттлинга. Его замедление при конкуренции объясняется планированием с малым относительным весом. Тем самым опыт подтверждает заявленные квоты и веса QoS. Порядок вытеснения в этом варианте не измерялся. [Ресурсы контейнеров](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/) · [Классы QoS](https://kubernetes.io/docs/concepts/workloads/pods/pod-qos/)
