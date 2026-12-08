# ОТВ. Лабораторная работа №1

## Запуск

Команды рассчитаны на macOS Apple Silicon с Homebrew и запущенным Docker Desktop.

```bash
brew install qemu iperf3
mkdir -p .local/host .local/docker
/usr/bin/time -l bash benchmark.sh .local/host 8G 2> .local/host/time.txt
docker compose up -d --build
docker compose exec -T bench /usr/bin/time -v -o /results/time.txt \
  bash /lab/benchmark.sh /results 8G
docker compose down
```

Для первой установки ВМ скачайте ARM64 ISO Rocky Linux. Скрипт создаст разреженный диск 10 ГиБ и копию UEFI-переменных в `.local/`. [Официальные ISO Rocky Linux](https://download.rockylinux.org/pub/rocky/10/isos/aarch64/)

```bash
curl -fL https://download.rockylinux.org/pub/rocky/10/isos/aarch64/Rocky-10-latest-aarch64-minimal.iso \
  -o .local/rocky-minimal.iso
bash start-vm.sh --install .local/rocky-minimal.iso
# После установки и выхода из установщика загрузите установленную ВМ.
bash start-vm.sh --gui
```

В гостевой системе создайте обычного пользователя с правом `sudo` в установщике. После входа подготовьте утилиты, последовательную консоль и доступ для копирования бенчмарка.

```bash
sudo dnf install -y iperf3 strace time iproute procps-ng openssh-server
sudo grubby --update-kernel=ALL --args="console=tty0 console=ttyAMA0,115200n8"
sudo systemctl enable sshd serial-getty@ttyAMA0.service
sudo poweroff
```

Запустите `bash start-vm.sh` на Mac. Во втором терминале замените `rocky_user` именем пользователя гостя и скопируйте скрипт.

```bash
scp -P 22320 benchmark.sh rocky_user@127.0.0.1:~/
```

В консоли гостя выполните замеры. Методика трассировки и команды Hard Track находятся в приложениях к отчёту.

```bash
/usr/bin/time -v -o ~/time.txt bash ~/benchmark.sh ~ 8G
cp ~/client.json ~/client-time.json
cp ~/server.json ~/server-time.json
strace -f -c -o ~/strace_vm.txt bash ~/benchmark.sh ~ 8G
```

[Полный отчёт](REPORT.md)

## Временные результаты: ВМ Rocky Linux в QEMU на macOS

Источник: один обычный прогон внутри ВМ, отдельный прогон под `strace` и ручной замер холодного старта.

- Гость: Rocky Linux 10.3 (Red Quartz), `aarch64`, ядро `6.12.0-264.16.1.el10_3.aarch64`.
- QEMU 10.2.2 запущен на macOS через HVF. Параметры ВМ: 1 vCPU, 4 ГиБ RAM. `nproc` в госте показал `1`.
- Нагрузка: один TCP-поток на `127.0.0.1:5209`, объём 8 ГиБ, блок 128 КиБ. Параметр `--interval 0.1` указан у клиента и сервера `iperf3`.

| Метрика | Значение |
|---|---:|
| Холодный старт до `localhost login:` | ≈22 с |
| Полное время выполнения `benchmark.sh` | 0,84 с |
| CPU user / system / сумма | 0,09 / 0,71 / 0,80 с |
| Средняя загрузка CPU по `time` | 97% |
| Максимальный RSS по GNU `time` | 3544 КиБ |
| Принято данных по `iperf3` | 8 589 934 592 байт |
| Время передачи по `iperf3` | 0,800788 с |
| Скорость TCP loopback на стороне приёмника | 85,8148 Гбит/с |
| Топ-3 системных вызова по количеству | `read` 68 858, `write` 65 558, `mmap` 186 |
| Топ-3 системных вызова по времени в `strace` | `wait4` 34,72%, `pselect6` 34,67%, `read` 17,99% |
| Всего системных вызовов / с ошибкой | 135 579 / 55 |
| PID сервера / клиента в госте | 1882 / 1885 |

Объём TCP передан полностью. Скорость относится к loopback внутри гостя. RSS приведён по GNU `time` для прогона, отдельного замера суммарного пика RSS двух процессов нет. Время системных вызовов снято в отдельном прогоне и не используется как время выполнения нагрузки.

### Холодный старт

Обе отметки сняты на macOS командой `date +%s`. Старт перед `sh start-vm.sh` — `1795136477`. Появление приглашения `localhost login:` — `1795136499`. Разница — 22 с. Замер имеет секундную точность и включает время реакции.

### Исходный вывод из гостя

<details>
<summary>Ресурсы ВМ: free -h</summary>

```text
               total        used        free      shared  buff/cache   available
Mem:           3.5Gi       290Mi       3.1Gi        12Mi       212Mi       3.2Gi
Swap:          1.0Gi          0B       1.0Gi
```

</details>

<details>
<summary>Обычный прогон: ~/time.txt</summary>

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
<summary>Обычный прогон: фрагмент ~/client-time.json</summary>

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
<summary>Отдельный прогон 8 ГиБ: ~/strace_vm.txt</summary>

Команда: `strace -f -c -o ~/strace_vm.txt bash ~/benchmark.sh ~ 8G`.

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
<summary>Строки iperf3 из ~/process_dump_vm_inside.txt</summary>

Дамп снят командой `ps -efL` через 0,2 с после запуска трассировки.

```text
root        1882    1880    1882  0    2 19:59 ttyAMA0  00:00:00 iperf3 --server --one-off --bind 127.0.0.1 --port 5209 --interval 0.1 --json
root        1882    1880    1887 31    2 19:59 ttyAMA0  00:00:00 iperf3 --server --one-off --bind 127.0.0.1 --port 5209 --interval 0.1 --json
root        1885    1880    1885  0    2 19:59 ttyAMA0  00:00:00 iperf3 --client 127.0.0.1 --port 5209 --parallel 1 --bytes 8G --length 128K --interval 0.1 --json
root        1885    1880    1886 36    2 19:59 ttyAMA0  00:00:00 iperf3 --client 127.0.0.1 --port 5209 --parallel 1 --bytes 8G --length 128K --interval 0.1 --json
```

</details>

## Docker Desktop на macOS

Контейнер собран на основе Rocky Linux 10.3 для ARM64. Ядро Docker Desktop: `7.0.14-linuxkit`. В контейнере проверены архитектура `aarch64`, версия `iperf3 3.21` и лимиты cgroup: `cpu.max = 100000 100000` и `memory.max = 4294967296`. Это квота одного CPU и 4 ГиБ RAM.

Нагрузка совпадает с прогоном в ВМ: 8 ГиБ, один TCP-поток через `127.0.0.1:5209`, блок 128 КиБ, интервал отчёта 0,1 с. Сборка образа и запуск приложения Docker Desktop прошли до измерения старта контейнера.

| Метрика | Значение |
|---|---:|
| Старт Compose до первого успешного `exec` | 0,316 с |
| Полное время выполнения `benchmark.sh` | 1,13 с |
| CPU user / system / сумма | 0,07 / 1,05 / 1,12 с |
| Средняя загрузка CPU по `time` | 99% |
| Максимальный RSS по GNU `time` | 3484 КиБ |
| Принято данных по `iperf3` | 8 589 934 592 байт |
| Время передачи по `iperf3` | 1,104583 с |
| Скорость TCP loopback на стороне приёмника | 62,2130 Гбит/с |
| Топ-3 системных вызова по количеству (повтор) | `read` 66 568, `write` 65 567, `mmap` 196 |
| Топ-3 системных вызова по времени (повтор) | `wait4` 37,58%, `pselect6` 37,29%, `read` 12,70% |
| Всего системных вызовов / с ошибкой на первом и повторном прогонах | 132 505 / 57 и 133 446 / 57 |
| PID сервера / клиента в выводе `docker compose top` | 1080 / 1083 |
| Процессы `iperf3` в выводе `ps` на macOS | Не видны |

Первый прогон под `strace` завершился внутри контейнера. Во время него сняты дампы процессов. Повтор на переднем плане обновил `strace_container.txt`, и его данные использованы для топ-3. Оба прогона с трассировкой отделены от замера обычного выполнения.

`docker compose top` возвращает PID из Linux-среды Docker Desktop. В выводе `ps` на физическом хосте видны `com.docker.backend` и `com.docker.virtualization`. Клиента и сервера `iperf3` в списке процессов macOS нет.

### Исходный вывод Docker

<details>
<summary>Старт контейнера</summary>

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
<summary>Обычный прогон: GNU time</summary>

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
<summary>Обычный прогон: sum_received из client-time.json</summary>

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
<summary>Первый прогон 8 ГиБ под strace</summary>

```text
% time     seconds  usecs/call     calls    errors syscall
------ ----------- ----------- --------- --------- ----------------
 37.57    2.550897      318862         8         2 wait4
 37.33    2.534811       23255       109           pselect6
 12.65    0.858978          13     65627           read
 12.34    0.837738          12     65567           write
  0.02    0.001621          17        95           getsockopt
  0.01    0.000872           4       196           mmap
  0.01    0.000749          12        59         1 openat
  0.01    0.000730         365         2           sendmsg
  0.01    0.000584          83         7           clone
  0.01    0.000442           6        72           rt_sigprocmask
  0.01    0.000420           4        92           mprotect
  0.00    0.000315          52         6           execve
  0.00    0.000278           3        83           munmap
  0.00    0.000229           1       140           rt_sigaction
  0.00    0.000218           2        79         3 close
  0.00    0.000172           3        45        17 newfstatat
  0.00    0.000157           2        57           fstat
  0.00    0.000157          78         2           connect
  0.00    0.000076           5        14         9 prctl
  0.00    0.000065           4        15         1 lseek
  0.00    0.000064           3        20         8 faccessat
  0.00    0.000046           3        13           set_robust_list
  0.00    0.000046           5         8           rseq
  0.00    0.000045          22         2           unlinkat
  0.00    0.000041          10         4           socket
  0.00    0.000039           6         6           recvmsg
  0.00    0.000038           4         8         8 ioctl
  0.00    0.000037           1        23           brk
  0.00    0.000033           2        13           getuid
  0.00    0.000033           2        13           getegid
  0.00    0.000032           2        13           geteuid
  0.00    0.000032           2        13           getgid
  0.00    0.000029          14         2           ftruncate
  0.00    0.000028           4         6           getsockname
  0.00    0.000027           4         6           setsockopt
  0.00    0.000025           6         4         1 fcntl
  0.00    0.000024           3         8           prlimit64
  0.00    0.000023           3         6           dup3
  0.00    0.000022           5         4         4 statfs
  0.00    0.000020           3         6           set_tid_address
  0.00    0.000020           6         3           rt_sigreturn
  0.00    0.000019           4         4           clock_gettime
  0.00    0.000016           4         4           getrusage
  0.00    0.000014           7         2           madvise
  0.00    0.000012           4         3           getpeername
  0.00    0.000011           1         6           getrandom
  0.00    0.000011           5         2         2 clone3
  0.00    0.000010           1         8           getpid
  0.00    0.000010           3         3           getppid
  0.00    0.000008           8         1           pipe2
  0.00    0.000007           3         2           bind
  0.00    0.000006           2         3           uname
  0.00    0.000004           4         1           getpgid
  0.00    0.000000           0         1           getcwd
  0.00    0.000000           0         1         1 mkdirat
  0.00    0.000000           0         1           sigaltstack
  0.00    0.000000           0         2           umask
  0.00    0.000000           0         1           listen
  0.00    0.000000           0         2           accept
  0.00    0.000000           0         2           shutdown
------ ----------- ----------- --------- --------- ----------------
100.00    6.790341          51    132505        57 total
```

</details>

<details>
<summary>Повторный прогон 8 ГиБ под strace</summary>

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
<summary>Процессы Linux: docker compose top bench</summary>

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
<summary>Процессы macOS: фильтр по iperf3 и Docker Desktop</summary>

```text
48861     1 /Applications/Docker.app/Contents/MacOS/com.docker.backend
48863 48861 /Applications/Docker.app/Contents/MacOS/com.docker.backend
48864 48861 /Applications/Docker.app/Contents/MacOS/com.docker.backend
48880 48864 /Applications/Docker.app/Contents/MacOS/com.docker.build
50155 48863 /Applications/Docker.app/Contents/MacOS/com.docker.virtualization
```

</details>

## Baseline напрямую на macOS

Этап 1. Замер на физическом Mac с ARM64 и ядром Darwin 25.4.0. Использован `iperf3 3.22` (cJSON 1.7.15). Обычный прогон передал 8 ГиБ по TCP через `127.0.0.1:5209` одним потоком, блоками 128 КиБ и с интервалом отчёта 0,1 с. Готовность сервера проверялась через `lsof` в [копии benchmark для macOS](.local/benchmark-macos.sh).

На macOS нагрузка выполнялась со штатным планированием, без лимитов CPU и памяти, заданных гостю QEMU и контейнеру. Обе стороны TCP могли исполняться параллельно. Это одна из причин, по которым результаты сравнивают конфигурации целиком.

| Метрика | Значение |
|---|---:|
| Старт среды | 0 с, macOS уже запущена |
| Полное время выполнения `benchmark.sh` | 0,66 с |
| CPU user / sys / сумма | 0,05 / 1,03 / 1,08 с |
| Максимальный RSS по macOS `time -l` | 2 424 832 байта (2,31 МиБ) |
| Peak memory footprint по `time -l` | 1 458 512 байт |
| Принято данных по `iperf3` | 8 589 934 592 байт |
| Время передачи по `iperf3` | 0,605072 с |
| Скорость TCP loopback на стороне приёмника | 113,5724 Гбит/с |
| Топ-3 событий Instruments по числу вызовов клиента | `write` 65 544, `mach_vm_protect_trap` 75, `mach_msg2_trap` 39 |
| Событий в таблице System Trace | 66 096, из них 65 872 BSD-вызова |
| Процессы `iperf3` в macOS `ps` | Видны, PID 52565 и 52571 |

Снимки `ps` и `top` сделаны во время отдельной передачи 32 ГиБ. В одном снимке `top` у двух процессов было 52,8% и 63,4% CPU. Это наблюдения в конкретный момент. Они не являются пиком CPU обычного прогона на 8 ГиБ. Показатель `MEM` в `top` приведён отдельно от RSS из `ps` и `time`.

Трассировка 8 ГиБ снята через Instruments System Trace с запуском клиента `iperf3` как цели. XML содержит ровно один процесс `iperf3 (52637)`. По категориям BSD в лидерах `write` (65 544), а у `sysctl`, `sys_fcntl` и `sys_close` по 23 вызова. Linux `strace -f` в двух других средах охватывал весь скрипт с сервером и клиентом. Для строк с числом вызовов в отчёте важен этот разный охват.

### Исходный вывод macOS

<details>
<summary>Обычный прогон: macOS time -l</summary>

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
<summary>Обычный прогон: sum_received из client.json</summary>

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
<summary>Снимок процессов на 32 ГиБ: ps</summary>

```text
  PID  PPID  %CPU    RSS COMM
52565 52562  48.5   2288 iperf3
52571 52562  56.4   2304 iperf3
```

</details>

<details>
<summary>Строки iperf3 из top на 32 ГиБ</summary>

```text
PID    COMMAND          %CPU  MEM
52571  iperf3           63.4  1392K+
52565  iperf3           52.8  1424K+
```

</details>

<details>
<summary>Прогон 8 ГиБ под Instruments: sum_received</summary>

```json
{
  "sum_received": {
    "start": 0,
    "end": 0.605141,
    "seconds": 0.605141,
    "bytes": 8589934592,
    "bits_per_second": 113559446039.84856,
    "sender": true
  }
}
```

</details>

Первичные файлы: [time.txt](.local/host/time.txt), [client.json](.local/host/client.json), [ps.txt](.local/host/ps.txt), [top.txt](.local/host/top.txt), [syscalls.xml](.local/host/syscalls.xml).
