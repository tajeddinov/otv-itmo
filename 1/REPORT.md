# Лабораторная работа №1. Виртуализация и контейнеризация

- **Студент**: Таджеддинов Рамиль Эмильевич, ИСУ 409659.
- **Вариант 3**: Network-bound: 1 vCPU и 4 ГиБ RAM.
- [Задание лабораторной](TASK.md)
- [Замеры и выводы команд](README.md)

## 1. Цель и вариант

Сравнить время запуска, расход CPU и памяти, системные вызовы и видимость процессов при выполнении одной сетевой нагрузки в трёх средах.

`409659 mod 4 = 3`, поэтому профиль нагрузки сетевой. Для нечётного ИСУ задание устанавливает лимит 1 vCPU и 4 ГиБ RAM. В опыте этот предел задан для ВМ и контейнера. Ресурсные условия baseline указаны отдельно.

## 2. Стенд и методика

Замеры выполнялись на Apple M3 Pro с macOS 26.4.1, Darwin 25.4.0, ARM64.

| Среда              | ОС и ядро                                                      | Ресурсы нагрузки                                                                                               |
| ------------------ | -------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------- |
| Baseline           | macOS, Darwin 25.4.0                                           | Обычное планирование macOS, без жёстких ограничений 1 CPU и 4 ГиБ                                              |
| Виртуальная машина | Rocky Linux 10.3 ARM64, Linux `6.12.0-264.16.1.el10_3.aarch64` | QEMU 10.2.2 с Apple HVF, `-smp 1 -m 4096`. В госте `nproc` показал 1, `free -h` показал 3,5 ГиБ в строке `Mem` |
| Контейнер          | Rocky Linux 10.3 ARM64, ядро Docker Desktop `7.0.14-linuxkit`  | Квота одного CPU `100000 100000` и предел памяти `4294967296` байт, проверены в cgroup                         |

### 2.1. Нагрузка

[benchmark.sh](benchmark.sh) запускает сервер и клиент `iperf3` в одной среде на `127.0.0.1:5209`. Клиент передаёт 8 ГиБ одним TCP-потоком, блоками по 128 КиБ. Интервал отчёта у обеих сторон равен 0,1 с. В Linux готовность сервера проверяет `ss`. Для macOS использована копия того же скрипта с проверкой через `lsof`. Команда её создания приведена в приложении А.

Во всех трёх обычных прогонах приёмник зарегистрировал 8 589 934 592 байта. Полное время измерено для всего скрипта с запуском и завершением процессов. Скорость взята из `sum_received.bits_per_second` в клиентском JSON и переведена в десятичные Гбит/с делением на 10⁹. Проверка для macOS по времени приёмника: `8 589 934 592 × 8 / 0,605072 / 10⁹ ≈ 113,57 Гбит/с`. TCP-трафик остаётся внутри loopback каждой среды. Измеренные значения характеризуют работу её локального TCP-стека. Физическая сеть, Docker bridge и виртуальная сетевая карта QEMU в передаче этих 8 ГиБ не участвуют.

### 2.2. Время старта

- **macOS** уже работала. По условию старт baseline принят за 0 с.
- **QEMU/HVF** запущен командой `sh start-vm.sh` после выключения гостя. Отметки сняты на физическом Mac командой `date +%s` перед запуском и при появлении `localhost login:`. Разница `1795136499 - 1795136477` составила примерно 22 с. Замер ручной и включает время реакции.
- **Docker Desktop** уже работал, образ был собран. Измерен интервал от `docker compose up -d --no-build --pull never` до успешного `docker compose exec -T bench true`. Получено 0,316 с, включая создание сети Compose и контейнера. Время готовности означает, что Docker смог выполнить команду в контейнере.

[Скрипт запуска QEMU](start-vm.sh) · [Конфигурация контейнера](docker-compose.yml) · [Сборка образа](Dockerfile)

### 2.3. CPU, память и трассировка

На macOS использован `/usr/bin/time -l`, в Rocky и Docker использован GNU `time -v`. CPU-время рассчитано как `user + system`. На macOS максимальный RSS выведен в байтах, в Linux он выведен в КиБ. Значение macOS переведено в КиБ делением на 1024. Этот показатель взят из `time` и характеризует максимальный RSS в его учёте. Суммарный пик памяти одновременно работающих клиента и сервера отдельно не измерялся.

Для системных вызовов сделаны отдельные прогоны с передачей 8 ГиБ. В QEMU и Docker команда `strace -f -c` охватила скрипт, клиента и сервер. На macOS Instruments System Trace захватил запущенного через `xcrun xctrace` клиента `iperf3` с PID 52637. В его таблицу входят вызовы BSD и Mach. В сравнительной таблице топ отсортирован по числу вызовов, а отличие охвата трассировок отмечено в самих ячейках.

## 3. Результаты сравнения

Таблица 1. Замеры передачи 8 ГиБ в трёх средах

| Метрика                                            |                                                                       Baseline macOS |                                                          QEMU/HVF |                                                              Docker Desktop |
| -------------------------------------------------- | -----------------------------------------------------------------------------------: | ----------------------------------------------------------------: | --------------------------------------------------------------------------: |
| Время старта среды, с                              |                                                                                    0 |                                                               ≈22 |                                                                       0,316 |
| Полное время выполнения скрипта, с                 |                                                                                 0,66 |                                                              0,84 |                                                                        1,13 |
| Время TCP-передачи по `iperf3`, с                  |                                                                             0,605072 |                                                          0,800788 |                                                                    1,104583 |
| TCP loopback, Гбит/с                               |                                                                               113,57 |                                                             85,81 |                                                                       62,21 |
| CPU-время `user + system`, с                       |                                                                                 1,08 |                                                              0,80 |                                                                        1,12 |
| Максимальный RSS по `time`, КиБ                    |                                                                                 2368 |                                                              3544 |                                                                        3484 |
| Разница времени скрипта относительно macOS, %      |                                                                                    0 |                                                             +27,3 |                                                                       +71,2 |
| Overhead CPU относительно macOS, %                 |                                                                                    0 |                                                             −25,9 |                                                                        +3,7 |
| Overhead RSS относительно macOS, %                 |                                                                                    0 |                                                             +49,7 |                                                                       +47,1 |
| Топ-3 системных вызова по количеству               | `write` 65 544, `mach_vm_protect_trap` 75, `mach_msg2_trap` 39 (клиент, Instruments) | `read` 68 858, `write` 65 558, `mmap` 186 (весь скрипт, `strace`) | `read` 66 568, `write` 65 567, `mmap` 196 (весь скрипт, повторный `strace`) |
| PID нагрузки виден из физической macOS через `ps`? |                                                                                   Да |                          Нет, гостевые PID принадлежат ядру Rocky |  Нет, PID доступны через `docker compose top` из Linux-среды Docker Desktop |

Относительные значения рассчитаны по формуле `(метрика среды / метрика macOS − 1) × 100%`. Например, для CPU в QEMU расчёт даёт `(0,80 / 1,08 − 1) × 100% ≈ −25,9%`. Для RSS в Docker получается `(3484 / 2368 − 1) × 100% ≈ +47,1%`. Знак показывает направление разницы. Например, QEMU потратил 0,80 с CPU против 1,08 с на macOS и при этом выполнялся дольше по обычным часам, 0,84 против 0,66 с. В macOS клиент и сервер могут работать одновременно на разных ядрах, поэтому суммарное CPU-время может превышать полное время прогона.

Каждое значение скорости и длительности относится к одному обычному прогону. Ядра ОС и режимы распределения ресурсов различаются. На macOS использовался `iperf3 3.22`, в Docker использовался `3.21`. Версия гостя QEMU в первичных данных не зафиксирована. Проценты показывают разницу между этими конфигурациями. Отдельный вклад виртуализации, ядра, лимита и версии инструмента по такой серии определить нельзя.

### 3.1. Графики

Рисунок 1. Время до готовности среды

```mermaid
xychart-beta
    title "Время до готовности среды"
    x-axis ["macOS", "QEMU/HVF", "Docker"]
    y-axis "Секунды" 0 --> 24
    bar [0, 22, 0.316]
```

Рисунок 2. Полное время выполнения скрипта на 8 ГиБ

```mermaid
xychart-beta
    title "Полное время выполнения скрипта"
    x-axis ["macOS", "QEMU/HVF", "Docker"]
    y-axis "Секунды" 0 --> 1.3
    bar [0.66, 0.84, 1.13]
```

Рисунок 3. Пропускная способность TCP loopback на стороне приёмника

```mermaid
xychart-beta
    title "Пропускная способность TCP loopback"
    x-axis ["macOS", "QEMU/HVF", "Docker"]
    y-axis "Гбит/с" 0 --> 125
    bar [113.57, 85.81, 62.21]
```

Рисунок 4. Вызовы `write` в сохранённых трассировках

```mermaid
xychart-beta
    title "Число вызовов write в трассировках"
    x-axis ["macOS: клиент", "QEMU: скрипт", "Docker: скрипт"]
    y-axis "Вызовы" 0 --> 70000
    bar [65544, 65558, 65567]
```

Столбцы показывают число событий `write` в полученных трассах. Для macOS область наблюдения включает клиент. Для Linux в неё входят скрипт, клиент и сервер.

### 3.2. Проверка видимости процессов

- **macOS baseline.** Во время дополнительного прогона на 32 ГиБ `ps` и `top` показали два процесса `iperf3` с PID 52565 и 52571. В снимке `top` у них было 52,8% и 63,4% CPU. Это текущие значения по снимку, а не пик основного прогона на 8 ГиБ.
- **QEMU.** Команда `ps -efL` внутри Rocky показала сервер с PID 1882, клиент с PID 1885 и их рабочие потоки. Из macOS виден процесс гипервизора QEMU. Гостевые PID существуют в таблице процессов ядра Rocky.
- **Docker Desktop.** `docker compose top bench` вернул PID сервера 1080 и клиента 1083. Снятый в тот же момент `ps` на физическом Mac показал процессы Docker Desktop, в том числе `com.docker.backend` и `com.docker.virtualization`. PID 1080 и 1083 относятся к Linux-среде Docker Desktop. На нативном Linux-хосте Docker родительское пространство PID может наблюдать процессы контейнера через `ps`. На Mac граница Linux-ВМ меняет точку наблюдения. [Пространства PID в Linux](https://man7.org/linux/man-pages/man7/pid_namespaces.7.html)

Команды и выводы для каждой среды приведены в приложении А. Снимок потока контейнера из родительского Linux PID namespace приведён в приложении Б.2. Для таблицы взят второй Docker-прогон с трассировкой. В README сохранены оба прогона и дополнительные замеры. [Расширенные первичные данные](README.md)

## 4. Этап 4. Ловушка в методологии

Отношение 1200/150 равно 8 для двух приведённых замеров. Чтобы отнести разницу к контейнеризации или виртуализации, остальные условия нужно сделать сопоставимыми.

1. **Разные носители и гарантии записи.** По протоколу запись для контейнера могла завершиться в RAM или кэше, а ВМ ждала синхронной записи на физический HDD. Такие измерения включают разный объём работы. Для корректного опыта нужен сопоставимый накопитель и одинаковый критерий окончания операции, например завершённый `fdatasync` в обеих средах.
2. **Несопоставимые пути I/O.** ВМ использовала эмуляцию IDE, а контейнер проходил через другой стек хранения Docker Desktop. Дополнительные задержки контроллера и драйвера учитываются вместе с издержками среды. Кроме того, `overlay2` описывает слои файловой системы. Тип носителя или тома нужно проверить отдельно. [Устройство OverlayFS в Docker](https://docs.docker.com/engine/storage/drivers/overlayfs-driver/)
3. **Разные лимиты CPU.** ВМ получила одно ядро, контейнер получил все доступные ядра. Запись, копирование данных, обработка файловой системы и работа драйвера тоже потребляют CPU. Сравнение требует одинаковых лимитов CPU и памяти и одинакового числа рабочих потоков.

В контрольном опыте следует использовать один физический хост и сопоставимый диск, фиксировать размер блока, объём, глубину очереди, синхронизацию и состояние кэша. На обеих сторонах можно запустить один профиль `fio` и повторить замеры с чередованием порядка. Для оценки нужны пропускная способность, задержка и разброс повторов. Отдельное сравнение IDE и virtio покажет вклад контроллера.

## 5. Этап 5. Архитектурное обоснование

### А. SaaS, который исполняет недоверенный Python-код

Для выполнения произвольного кода подходит короткоживущая ВМ или microVM на одно задание. Отдельное ядро добавляет границу между кодом арендатора и ОС оператора. Опыты с PID показывают эту границу: в гостевом Rocky есть собственные процессы `iperf3`, а в Docker процессы видит общее ядро Linux-среды. Видимость PID характеризует устройство изоляции. Для рабочей песочницы также нужны ограничения CPU, памяти, времени, сети и доступа к данным, запуск без привилегий и очистка состояния между заданиями.

Обычная QEMU-ВМ в опыте готовилась примерно 22 с. При коротких заданиях такой старт может заметно влиять на задержку, поэтому нагрузку стоит проверить с пулом готовых ВМ или runtime для microVM. Полученные 22 с описывают запуск Rocky в этом стенде. Время старта microVM проверяется отдельным замером.

### Б. Банковское приложение со старым ядром и монопольным доступом к устройству

Здесь нужна среда, которая загрузит Linux 3.10 и сможет передать приложению контроль над устройством. Контейнер использует ядро своего хоста, поэтому версия пользовательского окружения образа не меняет ядро, к которому загружается модуль. Начальный вариант для проверки: выделенная ВМ со старым ядром и эксклюзивным PCI passthrough, если платформа, IOMMU и оборудование это поддерживают. При невозможности проброса нужен выделенный физический сервер.

Измеренная ВМ иллюстрирует возможность запускать отдельное ядро. Совместимость Linux 3.10 с банковским драйвером и оборудованием в лабораторной не проверялась. Для решения важны испытание устройства, план сопровождения старого ядра и изоляция этой среды. Время старта влияет на восстановление после сбоя, но само по себе не решает вопрос совместимости.

### В. Каталог товаров с 50+ деплоями в день и масштабированием от 2 до 200 экземпляров

Для доверенного сервиса каталога подходят контейнеры под оркестратором. Подготовленный контейнер в эксперименте стал доступен через `exec` за 0,316 с, полная ВМ дошла до консоли примерно за 22 с. Быстрое создание экземпляров полезно при частых развёртываниях и масштабировании. Контейнеры можно размещать на ВМ, когда нужна отдельная граница изоляции для узлов.

В приложении следует измерять готовность принимать пользовательский трафик, включая загрузку образа, прогрев и подключение к зависимостям. Опыт измерил готовность простого контейнера и локальный TCP. Масштабирование до 200 реплик потребует проверки ёмкости кластера, лимитов, готовности реплик и работы с внешним состоянием.

## 6. Hard Track

### 6.1. Ручная квота CPU в cgroups v2 и проверка eBPF

Эксперимент выполнен напрямую в отдельном госте Ubuntu 24.04.4 ARM64 под QEMU/HVF, с 1 vCPU и 4 ГиБ RAM. Ядро гостя — `6.8.0-106-generic`. Контрольная группа создана вручную в `/sys/fs/cgroup`. Для неё задан `memory.max=4294967296`, а PID генератора нагрузки записан в `cgroup.procs` перед `exec yes`.

В обоих прогонах `yes > /dev/null` работал около четырёх секунд. В контрольном прогоне `cpu.max=max 100000` оставлял группу без квоты CPU. Во втором прогоне `50000 100000` давал группе 50 мс CPU на каждый период в 100 мс. Квота в 0,5 CPU выбрана специально, чтобы один вычислительный процесс на одном vCPU превысил предел. Этот прогон проверяет механизм ограничения CPU. Для основного сетевого сравнения использованы замеры из раздела 3. [Интерфейс CPU в cgroups v2](https://docs.kernel.org/admin-guide/cgroup-v2.html#cpu-interface-files)

| Приращение за прогон | Контроль, `max 100000` | Квота, `50000 100000` |
| --- | ---: | ---: |
| `usage_usec`, мкс CPU | 3 995 907 | 2 037 372 |
| `nr_periods` | 0 | 40 |
| `nr_throttled` | 0 | 40 |
| `throttled_usec`, мкс | 0 | 1 960 035 |

С квотой процесс получил около **2,04 с CPU** вместо **4,00 с** за сопоставимое время. Ядро зафиксировало ограничение во всех **40** учтённых периодах. Суммарное время ограничения составило **1,96 с**. eBPF-проба `kfunc:throttle_cfs_rq` через `bpftrace 0.20.2` считала вызовы только для идентификатора экспериментальной cgroup. За оба прогона она зарегистрировала **40** вызовов. Это совпало с приращением `nr_throttled`. Скрипт и исходный вывод приведены в приложении Б.1.

### 6.2. Вход в PID и NET namespaces через nsenter

В Docker Desktop запущен отдельный контейнер нагрузки с 1 CPU и 4 ГиБ памяти. Сервер `iperf3` слушал `127.0.0.1:5209` внутри контейнера. С macOS через `docker inspect` получен PID **69953** в Linux-ВМ Docker Desktop. Для запуска Linux-утилиты использован отдельный диагностический контейнер с `--pid host` и собственной сетью `--network none`. Из него `ps -L` на Linux-хосте показал процесс и его LWP. Строка `NSpid: 69953 1` связала внешний PID с PID 1 внутри контейнера.

Из диагностической среды выполнен `nsenter -t 69953 --pid --net --mount --root --wdns=/`. Параметры `--pid` и `--net` переключили пространства имён. Параметры `--mount` и `--root` дали командам представление целевого `/proc` и файловой системы. [Руководство nsenter](https://man7.org/linux/man-pages/man1/nsenter.1.html)

| Точка наблюдения | PID namespace | NET namespace | Сервер TCP/5209 |
| --- | --- | --- | --- |
| Диагностическая среда до входа | `pid:[4026531836]` | `net:[4026532696]` | Пустой вывод `ss` для её loopback |
| Целевой процесс по `/proc/69953/ns` | `pid:[4026532559]` | `net:[4026532561]` | `iperf3` запущен с внешним PID 69953 |
| Команда после `nsenter` | `pid:[4026532559]` | `net:[4026532561]` | `ss` показал `127.0.0.1:5209`, PID 1 |

Совпадение идентификаторов подтвердило вход в оба пространства имён. `ps -efL` после входа показал сервер как PID **1**, а односекундное подключение клиента через целевой loopback прошло успешно. Для входа использован `nsenter` с внешним PID. Команды и вывод приведены в приложении Б.2.

## 7. Выводы

В этом запуске полный цикл TCP-нагрузки занял 0,66 с на macOS, 0,84 с в QEMU/HVF и 1,13 с в Docker Desktop. Из подготовленных сред быстрее стал доступен контейнер. Результат относится к запуску на одном Mac при разных ядрах и ресурсных ограничениях.

Дампы показали три точки наблюдения: родные процессы в `ps` macOS, отдельные PID в гостевом Rocky и PID Linux-контейнера через Docker Engine. Для выбора среды полезно разделять скорость готовности приложения, производительность самой нагрузки и требуемую границу изоляции.

## Приложение А. Команды и первичный вывод

### А.0. Этап 0. Скрипт нагрузки

Ниже приведён исходный `benchmark.sh` для Linux-сред.

```bash
#!/usr/bin/env bash
set -euo pipefail

out=${1:?Укажи каталог для результатов}
bytes=${2:-8G}
mkdir -p "$out"

iperf3 --server --one-off --bind 127.0.0.1 --port 5209 \
  --interval 0.1 --json > "$out/server.json" &
server_pid=$!
trap 'kill "$server_pid" 2>/dev/null || true' EXIT

for attempt in {1..100}; do
  if ss -H -ltn 'sport = :5209' | grep -q '127\.0\.0\.1:5209'; then
    break
  fi
  kill -0 "$server_pid"
  sleep 0.02
done

iperf3 --client 127.0.0.1 --port 5209 --parallel 1 \
  --bytes "$bytes" --length 128K --interval 0.1 --json > "$out/client.json"

wait "$server_pid"
trap - EXIT
```

### А.1. Этап 1. Baseline на macOS

Сначала из каталога лабораторной подготовлена копия скрипта. Команда сохраняет параметры передачи из Linux-версии и меняет проверку готовности локального сервера.

```bash
mkdir -p .local/host
sed '/if ss -H -ltn/c\
  if /usr/sbin/lsof -nP -a -p "$server_pid" -iTCP:5209 -sTCP:LISTEN >/dev/null; then
' benchmark.sh > .local/benchmark-macos.sh

/usr/bin/time -l bash .local/benchmark-macos.sh .local/host 8G \
  2> .local/host/time.txt
```

Для снимков процессов запущен отдельный прогон на 32 ГиБ, чтобы увидеть два процесса до завершения передачи.

```bash
bash .local/benchmark-macos.sh .local/host/process-check 32G </dev/null &
sleep 0.3
ps -axo pid,ppid,%cpu,rss,comm | grep -E 'PID|[i]perf3'
top -l 2 -s 1 -o cpu -n 20 -stats pid,command,cpu,mem
wait $!
```

Системные вызовы снимались во время ещё одной передачи 8 ГиБ. Сервер запускался отдельно, а Instruments запускал и записывал клиент.

```bash
iperf3 --server --one-off --bind 127.0.0.1 --port 5209 --interval 0.1 \
  --json > .local/host/server-xctrace.json </dev/null &

xcrun xctrace record --template 'System Trace' --no-prompt \
  --output .local/host/iperf-client.trace \
  --target-stdout .local/host/client-xctrace.json \
  --launch -- "$(command -v iperf3)" \
  --client 127.0.0.1 --port 5209 --parallel 1 \
  --bytes 8G --length 128K --interval 0.1 --json

xcrun xctrace export --input .local/host/iperf-client.trace \
  --xpath '/trace-toc/run/data/table[@schema="syscall"]' \
  > .local/host/syscalls.xml
```

При подсчёте строки XML сгруппированы по имени вызова с разрешением ссылок `id` и `ref`. Все 66 096 строк относятся к клиенту с PID 52637. Из них 65 872 записи относятся к BSD-вызовам. После `write` (65 544) среди BSD-вызовов по 23 записи получили `sysctl`, `sys_fcntl` и `sys_close`.

<details>
<summary>macOS: полный вывод time -l</summary>

```text
        0.66 real         0.05 user         1.03 sys
             2424832  maximum resident set size
                   0  average shared memory size
                   0  average unshared data size
                   0  average unshared stack size
                2513  page reclaims
                  36  page faults
                   0  swaps
                   0  block input operations
                   0  block output operations
               65555  messages sent
              131832  messages received
                   4  signals received
               23152  voluntary context switches
                 395  involuntary context switches
            26880730  instructions retired
            14475233  cycles elapsed
             1458512  peak memory footprint
```

</details>

<details>
<summary>macOS: принятые данные обычного прогона</summary>

```json
{
    "sum_received": {
        "start": 0,
        "end": 0.605072,
        "seconds": 0.605072,
        "bytes": 8589934592,
        "bits_per_second": 113572395906.60284,
        "sender": true
    }
}
```

</details>

<details>
<summary>macOS: снимок ps на 32 ГиБ</summary>

```text
  PID  PPID  %CPU    RSS COMM
52565 52562  48.5   2288 iperf3
52571 52562  56.4   2304 iperf3
```

</details>

<details>
<summary>macOS: строки iperf3 из top</summary>

```text
PID    COMMAND          %CPU  MEM
52571  iperf3           63.4  1392K+
52565  iperf3           52.8  1424K+
```

</details>

### А.2. Этап 2. Виртуальная машина QEMU/HVF

Rocky Linux установлен в QEMU с ARM64 ISO. Для запуска использованы диск `rocky.qcow2` и хранилище переменных UEFI `rocky-vars.fd`. Скрипт [start-vm.sh](start-vm.sh) подключает последовательную консоль к терминалу macOS. Ниже показан запуск уже установленной ВМ.

```bash
date +%s
sh start-vm.sh
```

При появлении `localhost login:` во втором терминале macOS вызван `date +%s`. Исходные отметки доступа к консоли: 1795136477 и 1795136499. Внутри Rocky выполнены проверки ресурсов и основной замер. Копия `benchmark.sh` находилась в домашнем каталоге гостя.

```bash
nproc
free -h
/usr/bin/time -v -o ~/time.txt bash ~/benchmark.sh ~ 8G
```

Для отдельного прогона с трассировкой использовались:

```bash
strace -f -c -o ~/strace_vm.txt bash ~/benchmark.sh ~ 8G &
sleep 0.2
ps -efL > ~/process_dump_vm_inside.txt
wait "$!"
```

<details>
<summary>QEMU: полный вывод time -v</summary>

```text
Command being timed: "bash /root/benchmark.sh /root 8G"
User time (seconds): 0.09
System time (seconds): 0.71
Percent of CPU this job got: 97%
Elapsed (wall clock) time (h:mm:ss or m:ss): 0:00.84
Average shared text size (kbytes): 0
Average unshared data size (kbytes): 0
Average stack size (kbytes): 0
Average total size (kbytes): 0
Maximum resident set size (kbytes): 3544
Average resident set size (kbytes): 0
Major (requiring I/O) page faults: 4
Minor (reclaiming a frame) page faults: 2050
Voluntary context switches: 33201
Involuntary context switches: 29743
Swaps: 0
File system inputs: 408
File system outputs: 544
Socket messages sent: 0
Socket messages received: 0
Signals delivered: 0
Page size (bytes): 4096
Exit status: 0
```

</details>

<details>
<summary>QEMU: принятые данные обычного прогона</summary>

```json
{
    "sum_received": {
        "start": 0,
        "end": 0.800788,
        "seconds": 0.800788,
        "bytes": 8589934592,
        "bits_per_second": 85814818323.9509,
        "sender": true
    }
}
```

</details>

<details>
<summary>QEMU: полный вывод strace</summary>

```text
% time     seconds  usecs/call     calls    errors syscall
------ ----------- ----------- --------- --------- ----------------
 34.72    0.805185      100648         8         2 wait4
 34.67    0.804007       17106        47           pselect6
 17.99    0.417288           6     68858           read
 12.61    0.292343           4     65558           write
  0.00    0.000059           1        33           getsockopt
  0.00    0.000031           0        79         3 close
  0.00    0.000029           0       186           mmap
  0.00    0.000022           0        64         6 openat
  0.00    0.000019           6         3           futex
  0.00    0.000018           0        76           munmap
  0.00    0.000010           5         2           shutdown
  0.00    0.000007           0       140           rt_sigaction
  0.00    0.000006           0        86           mprotect
  0.00    0.000006           3         2           madvise
  0.00    0.000003           0        55           fstat
  0.00    0.000002           0         4           clock_gettime
  0.00    0.000002           0        72           rt_sigprocmask
  0.00    0.000002           0         4           getrusage
  0.00    0.000000           0         6           dup3
  0.00    0.000000           0         4         1 fcntl
  0.00    0.000000           0         6         2 ioctl
  0.00    0.000000           0         1         1 mkdirat
  0.00    0.000000           0         2           unlinkat
  0.00    0.000000           0         4           statfs
  0.00    0.000000           0         2           ftruncate
  0.00    0.000000           0        20         6 faccessat
  0.00    0.000000           0         1           pipe2
  0.00    0.000000           0        13         1 lseek
  0.00    0.000000           0        58        29 newfstatat
  0.00    0.000000           0         6           set_tid_address
  0.00    0.000000           0        13           set_robust_list
  0.00    0.000000           0         1           sigaltstack
  0.00    0.000000           0         3           rt_sigreturn
  0.00    0.000000           0         1           getpgid
  0.00    0.000000           0         3           uname
  0.00    0.000000           0         2           umask
  0.00    0.000000           0         6         4 prctl
  0.00    0.000000           0         8           getpid
  0.00    0.000000           0         3           getppid
  0.00    0.000000           0        13           getuid
  0.00    0.000000           0        13           geteuid
  0.00    0.000000           0        13           getgid
  0.00    0.000000           0        13           getegid
  0.00    0.000000           0         4           socket
  0.00    0.000000           0         2           bind
  0.00    0.000000           0         1           listen
  0.00    0.000000           0         2           accept
  0.00    0.000000           0         2           connect
  0.00    0.000000           0         6           getsockname
  0.00    0.000000           0         3           getpeername
  0.00    0.000000           0         6           setsockopt
  0.00    0.000000           0         2           sendmsg
  0.00    0.000000           0         2           recvmsg
  0.00    0.000000           0        18           brk
  0.00    0.000000           0         5           clone
  0.00    0.000000           0         6           execve
  0.00    0.000000           0         8           prlimit64
  0.00    0.000000           0         6           getrandom
  0.00    0.000000           0         8           rseq
  0.00    0.000000           0         2           clone3
------ ----------- ----------- --------- --------- ----------------
100.00    2.319039          17    135579        55 total
```

</details>

<details>
<summary>QEMU: процессы и потоки iperf3 внутри гостя</summary>

```text
root        1882    1880    1882  0    2 19:59 ttyAMA0  00:00:00 iperf3 --server --one-off --bind 127.0.0.1 --port 5209 --interval 0.1 --json
root        1882    1880    1887 31    2 19:59 ttyAMA0  00:00:00 iperf3 --server --one-off --bind 127.0.0.1 --port 5209 --interval 0.1 --json
root        1885    1880    1885  0    2 19:59 ttyAMA0  00:00:00 iperf3 --client 127.0.0.1 --port 5209 --parallel 1 --bytes 8G --length 128K --interval 0.1 --json
root        1885    1880    1886 36    2 19:59 ttyAMA0  00:00:00 iperf3 --client 127.0.0.1 --port 5209 --parallel 1 --bytes 8G --length 128K --interval 0.1 --json
```

</details>

### А.3. Этап 3. Docker Desktop

Собран образ по [Dockerfile](Dockerfile), где подготовлены `iperf3`, `time`, `strace` и утилиты для проверки процессов и сокетов. Пределы CPU и памяти заданы в [docker-compose.yml](docker-compose.yml). Все команды выполнены из каталога лабораторной на macOS.

```bash
mkdir -p .local/docker
docker compose build

{ time (
  docker compose up -d --no-build --pull never &&
  docker compose exec -T bench true
); } 2>&1 | tee .local/docker/start.txt

docker compose exec -T bench cat /sys/fs/cgroup/cpu.max /sys/fs/cgroup/memory.max
docker compose exec -T bench /usr/bin/time -v -o /results/time.txt \
  bash /lab/benchmark.sh /results 8G
```

Первый прогон с `strace` дал 132 505 системных вызовов. Во время него внешний список процессов собран командами `docker compose top bench` и `ps -axo pid,ppid,comm` на macOS. Повтор на переднем плане дал 133 446 системных вызовов. Топ из этого повтора приведён в таблице 1.

```bash
docker compose exec -T bench strace -f -c -o /results/strace_container.txt \
  bash /lab/benchmark.sh /results 8G </dev/null
```

<details>
<summary>Docker: время до первого успешного exec</summary>

```text
 Network otv-lab1_default Creating
 Network otv-lab1_default Created
 Container otv-lab1-bench-1 Creating
 Container otv-lab1-bench-1 Created
 Container otv-lab1-bench-1 Starting
 Container otv-lab1-bench-1 Started
( docker compose up -d --no-build --pull never && docker compose exec -T benc)  0.04s user 0.02s system 19% cpu 0.316 total
```

</details>

<details>
<summary>Docker: полный вывод time -v</summary>

```text
	Command being timed: "bash /lab/benchmark.sh /results 8G"
	User time (seconds): 0.07
	System time (seconds): 1.05
	Percent of CPU this job got: 99%
	Elapsed (wall clock) time (h:mm:ss or m:ss): 0:01.13
	Average shared text size (kbytes): 0
	Average unshared data size (kbytes): 0
	Average stack size (kbytes): 0
	Average total size (kbytes): 0
	Maximum resident set size (kbytes): 3484
	Average resident set size (kbytes): 0
	Major (requiring I/O) page faults: 2
	Minor (reclaiming a frame) page faults: 2156
	Voluntary context switches: 25509
	Involuntary context switches: 17
	Swaps: 0
	File system inputs: 0
	File system outputs: 542
	Socket messages sent: 0
	Socket messages received: 0
	Signals delivered: 0
	Page size (bytes): 4096
	Exit status: 0
```

</details>

<details>
<summary>Docker: принятые данные обычного прогона</summary>

```json
{
    "sum_received": {
        "start": 0,
        "end": 1.104583,
        "seconds": 1.104583,
        "bytes": 8589934592,
        "bits_per_second": 62213049391.489815,
        "sender": true
    }
}
```

</details>

<details>
<summary>Docker: полный вывод повторного strace</summary>

```text
% time     seconds  usecs/call     calls    errors syscall
------ ----------- ----------- --------- --------- ----------------
 37.58    2.550559      318819         8         2 wait4
 37.29    2.530719       23217       109           pselect6
 12.70    0.861803          12     66568           read
 12.29    0.834243          12     65567           write
  0.03    0.001710          18        95           getsockopt
  0.02    0.001408           7       196           mmap
  0.02    0.001041          17        59         1 openat
  0.01    0.000758         379         2           sendmsg
  0.01    0.000532           5        92           mprotect
  0.01    0.000471          67         7           clone
  0.01    0.000449           5        83           munmap
  0.01    0.000388           4        79         3 close
  0.00    0.000328           4        72           rt_sigprocmask
  0.00    0.000311          51         6           execve
  0.00    0.000279           4        57           fstat
  0.00    0.000254           1       140           rt_sigaction
  0.00    0.000190          95         2           connect
  0.00    0.000178           3        45        17 newfstatat
  0.00    0.000102           4        23           brk
  0.00    0.000075           3        20         8 faccessat
  0.00    0.000068           4        15         1 lseek
  0.00    0.000066           4        14         9 prctl
  0.00    0.000062          15         4           socket
  0.00    0.000057           7         8           rseq
  0.00    0.000056           4        13           set_robust_list
  0.00    0.000041          20         2           unlinkat
  0.00    0.000040           6         6           recvmsg
  0.00    0.000037           4         8         8 ioctl
  0.00    0.000037           4         8           prlimit64
  0.00    0.000035           5         6           getsockname
  0.00    0.000032           5         6           setsockopt
  0.00    0.000031           7         4         4 statfs
  0.00    0.000028           4         6           set_tid_address
  0.00    0.000028          14         2           shutdown
  0.00    0.000027           4         6           dup3
  0.00    0.000024           6         4           clock_gettime
  0.00    0.000023           3         6           getrandom
  0.00    0.000020           5         4         1 fcntl
  0.00    0.000019           4         4           getrusage
  0.00    0.000019           1        13           getegid
  0.00    0.000017           1        13           getuid
  0.00    0.000017           1        13           geteuid
  0.00    0.000017           1        13           getgid
  0.00    0.000016           8         2           madvise
  0.00    0.000015           1         8           getpid
  0.00    0.000015           5         3           getppid
  0.00    0.000014           4         3           rt_sigreturn
  0.00    0.000014           4         3           getpeername
  0.00    0.000014           7         2         2 clone3
  0.00    0.000013           4         3           uname
  0.00    0.000008           8         1           getcwd
  0.00    0.000008           8         1         1 mkdirat
  0.00    0.000008           4         2           bind
  0.00    0.000006           3         2           ftruncate
  0.00    0.000006           6         1           pipe2
  0.00    0.000006           6         1           sigaltstack
  0.00    0.000006           6         1           getpgid
  0.00    0.000006           3         2           umask
  0.00    0.000000           0         1           listen
  0.00    0.000000           0         2           accept
------ ----------- ----------- --------- --------- ----------------
100.00    6.786754          50    133446        57 total
```

</details>

<details>
<summary>Docker: процессы по данным Docker Engine</summary>

```text
SERVICE  #   UID   PID   PPID  C   STIME  TTY  TIME      CMD
bench    1   root  932   907   0   01:30  ?    00:00:00  /usr/bin/coreutils --coreutils-prog-shebang=sleep /usr/bin/sleep infinity
bench    1   root  1070  907   33  01:32  ?    00:00:00  strace -f -c -o /results/strace_container.txt bash /lab/benchmark.sh /results 8G
bench    1   root  1078  1070  0   01:32  ?    00:00:00  bash /lab/benchmark.sh /results 8G
bench    1   root  1080  1078  25  01:32  ?    00:00:00  iperf3 --server --one-off --bind 127.0.0.1 --port 5209 --interval 0.1 --json
bench    1   root  1083  1078  30  01:32  ?    00:00:00  iperf3 --client 127.0.0.1 --port 5209 --parallel 1 --bytes 8G --length 128K --interval 0.1 --json
```

</details>

<details>
<summary>Docker: процессы по данным ps в физической macOS</summary>

```text
48861     1 /Applications/Docker.app/Contents/MacOS/com.docker.backend
48863 48861 /Applications/Docker.app/Contents/MacOS/com.docker.backend
48864 48861 /Applications/Docker.app/Contents/MacOS/com.docker.backend
48880 48864 /Applications/Docker.app/Contents/MacOS/com.docker.build
50155 48863 /Applications/Docker.app/Contents/MacOS/com.docker.virtualization
```

</details>

## Приложение Б. Команды и вывод Hard Track

### Б.1. cgroups v2 и eBPF в госте QEMU

Скрипт выполнен от root внутри гостевой Ubuntu. Он останавливает нагрузку и пробу eBPF и удаляет контрольную группу при выходе.

```bash
#!/usr/bin/env bash
set -euo pipefail

cg=/sys/fs/cgroup/otv-lab1-hardtrack
mkdir "$cg"
trace_log=$(mktemp)
worker_pid=
trace_pid=

cleanup() {
  if [[ -n $worker_pid ]]; then
    kill -TERM "$worker_pid" 2>/dev/null || true
    wait "$worker_pid" 2>/dev/null || true
  fi
  if [[ -n $trace_pid ]]; then
    kill -INT "$trace_pid" 2>/dev/null || true
    wait "$trace_pid" 2>/dev/null || true
  fi
  rm -f "$trace_log"
  rmdir "$cg"
}
trap cleanup EXIT

uname -r
printf 'vCPU='
nproc
stat -fc 'cgroup fs: %T' /sys/fs/cgroup
bpftrace --version
printf '4294967296\n' > "$cg/memory.max"
printf 'memory.max='
cat "$cg/memory.max"

probe=$(cat <<BPF
BEGIN { printf("probe_ready\n"); }
kfunc:throttle_cfs_rq
/args.cfs_rq->tg->css.cgroup->kn->id == cgroupid("$cg")/
{
  @kernel_throttles = count();
}
BPF
)
stdbuf -oL bpftrace -q -e "$probe" > "$trace_log" 2>&1 &
trace_pid=$!
for attempt in {1..80}; do
  if grep -q '^probe_ready$' "$trace_log"; then
    break
  fi
  if ! kill -0 "$trace_pid" 2>/dev/null; then
    cat "$trace_log"
    exit 1
  fi
  sleep 0.1
done
grep -q '^probe_ready$' "$trace_log" || { cat "$trace_log"; exit 1; }

run_load() {
  printf '\n[%s] cpu.max=' "$1"
  cat "$cg/cpu.max"
  printf '%s\n' 'cpu.stat before'
  cat "$cg/cpu.stat"
  bash -c 'printf "%s\n" "$$" > "$1/cgroup.procs"; exec yes > /dev/null' _ "$cg" &
  worker_pid=$!
  sleep 0.1
  printf 'worker PID=%s, cgroup=' "$worker_pid"
  cat "/proc/$worker_pid/cgroup"
  sleep 3.9
  kill -TERM "$worker_pid"
  wait "$worker_pid" || [[ $? -eq 143 ]]
  worker_pid=
  printf '%s\n' 'cpu.stat after'
  cat "$cg/cpu.stat"
}

printf 'max 100000\n' > "$cg/cpu.max"
run_load unlimited
printf '50000 100000\n' > "$cg/cpu.max"
run_load limited

kill -INT "$trace_pid"
wait "$trace_pid"
trace_pid=
printf '\n%s\n' 'eBPF output'
printf '%s\n' "$probe"
cat "$trace_log"
```

Фактический вывод.

```text
6.8.0-106-generic
vCPU=1
cgroup fs: cgroup2fs
bpftrace v0.20.2
memory.max=4294967296

[unlimited] cpu.max=max 100000
cpu.stat before
usage_usec 0
user_usec 0
system_usec 0
core_sched.force_idle_usec 0
nr_periods 0
nr_throttled 0
throttled_usec 0
nr_bursts 0
burst_usec 0
worker PID=3452, cgroup=0::/otv-lab1-hardtrack
cpu.stat after
usage_usec 3995907
user_usec 911522
system_usec 3084385
core_sched.force_idle_usec 0
nr_periods 0
nr_throttled 0
throttled_usec 0
nr_bursts 0
burst_usec 0

[limited] cpu.max=50000 100000
cpu.stat before
usage_usec 3995907
user_usec 911522
system_usec 3084385
core_sched.force_idle_usec 0
nr_periods 0
nr_throttled 0
throttled_usec 0
nr_bursts 0
burst_usec 0
worker PID=3459, cgroup=0::/otv-lab1-hardtrack
cpu.stat after
usage_usec 6033279
user_usec 1348697
system_usec 4684582
core_sched.force_idle_usec 0
nr_periods 40
nr_throttled 40
throttled_usec 1960035
nr_bursts 0
burst_usec 0

eBPF output
BEGIN { printf("probe_ready\n"); }
kfunc:throttle_cfs_rq
/args.cfs_rq->tg->css.cgroup->kn->id == cgroupid("/sys/fs/cgroup/otv-lab1-hardtrack")/
{
  @kernel_throttles = count();
}
probe_ready


@kernel_throttles: 40
```

### Б.2. Вход через nsenter и снимок потока с Linux-хоста

Скрипт запущен с macOS через Docker CLI с контекстом `desktop-linux`. Использован подготовленный образ `otv-lab1-bench:latest`. Диагностический контейнер удаляется после выполнения, а контейнер с сервером удаляется по завершении скрипта.

```bash
#!/usr/bin/env bash
set -euo pipefail

image=otv-lab1-bench:latest
target=$(docker run -d --pull never --cpus=1 --memory=4g --network bridge \
  "$image" iperf3 --server --bind 127.0.0.1 --port 5209)
trap 'docker rm -f "$target" >/dev/null' EXIT
target_pid=$(docker inspect -f '{{.State.Pid}}' "$target")

docker inspect -f 'Image={{.Config.Image}} PID={{.State.Pid}} NanoCpus={{.HostConfig.NanoCpus}} Memory={{.HostConfig.Memory}}' "$target"

docker run --rm -i --pull never --pid host --network none \
  --cap-add SYS_ADMIN --cap-add SYS_PTRACE --security-opt seccomp=unconfined \
  "$image" bash -e -s -- "$target_pid" <<'OUTSIDE'
pid=$1
outer_pid=$(readlink /proc/self/ns/pid)
outer_net=$(readlink /proc/self/ns/net)
target_pid=$(readlink "/proc/$pid/ns/pid")
target_net=$(readlink "/proc/$pid/ns/net")

printf '\nOutside: pid=%s net=%s\n' "$outer_pid" "$outer_net"
printf 'Target:  pid=%s net=%s\n' "$target_pid" "$target_net"
test "$outer_pid" != "$target_pid"
test "$outer_net" != "$target_net"
grep '^NSpid:' "/proc/$pid/status"
ps -L -p "$pid" -o pid,ppid,lwp,args
printf 'Outside listener on TCP/5209: '
outside_listener=$(ss -H -ltn 'sport = :5209')
test -z "$outside_listener"
printf 'none\n'

nsenter -t "$pid" --pid --net --mount --root --wdns=/ bash -e -s -- "$target_pid" "$target_net" <<'INSIDE'
pid_ns=$(readlink /proc/self/ns/pid)
net_ns=$(readlink /proc/self/ns/net)
printf '\nInside:  pid=%s net=%s\n' "$pid_ns" "$net_ns"
test "$pid_ns" = "$1"
test "$net_ns" = "$2"
ps -efL | awk 'NR == 1 || $2 == 1'
ip -br -4 addr show up
ss -lntp 'sport = :5209'
iperf3 --client 127.0.0.1 --port 5209 --time 1
INSIDE
OUTSIDE
```

Фактический вывод.

```text
Image=otv-lab1-bench:latest PID=69953 NanoCpus=1000000000 Memory=4294967296

Outside: pid=pid:[4026531836] net=net:[4026532696]
Target:  pid=pid:[4026532559] net=net:[4026532561]
NSpid:	69953	1
  PID  PPID   LWP COMMAND
69953 69929 69953 iperf3 --server --bind 127.0.0.1 --port 5209
Outside listener on TCP/5209: none

Inside:  pid=pid:[4026532559] net=net:[4026532561]
UID          PID    PPID     LWP  C NLWP STIME TTY          TIME CMD
root           1       0       1  0    1 22:19 ?        00:00:00 iperf3 --server --bind 127.0.0.1 --port 5209
lo               UNKNOWN        127.0.0.1/8
eth0@if62        UP             172.17.0.2/16
State  Recv-Q Send-Q Local Address:Port Peer Address:PortProcess
LISTEN 0      4096       127.0.0.1:5209      0.0.0.0:*    users:(("iperf3",pid=1,fd=3))
Connecting to host 127.0.0.1, port 5209
[  5] local 127.0.0.1 port 36672 connected to 127.0.0.1 port 5209
[ ID] Interval           Transfer     Bitrate         Retr  Cwnd
[  5]   0.00-1.00   sec  14.6 GBytes   125 Gbits/sec    0   1.31 MBytes
- - - - - - - - - - - - - - - - - - - - - - - - -
[ ID] Interval           Transfer     Bitrate         Retr
[  5]   0.00-1.00   sec  14.6 GBytes   125 Gbits/sec    0            sender
[  5]   0.00-1.00   sec  14.6 GBytes   125 Gbits/sec                  receiver

iperf Done.
```
