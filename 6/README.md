# OpenNebula, LXD Edge и OpenRemote

Стенд рассчитан на macOS Apple Silicon с Lima. Для ВМ нужно 6 ГиБ RAM и достаточно свободного места для образов. Каталог [stack](stack/) содержит фактическую конфигурацию OpenRemote, Keycloak, PostgreSQL, Mosquitto и Nginx.

## 1. Ubuntu и LXD

На Mac запустите отдельную ВМ и откройте её оболочку.

```bash
limactl start --yes --name=otv-lab6 --vm-type=vz --cpus=3 --memory=6 --disk=16 \
  --mount-none --set '.containerd.user=false' template:ubuntu-24.04
limactl shell otv-lab6 sudo -i
```

В Ubuntu настройте LXD и Edge-контейнер.

```bash
apt-get update
apt-get install -y curl openssh-server snapd
snap install lxd --channel=5.21/stable
/snap/bin/lxd init --preseed <<'YAML'
networks:
- name: lxdbr0
  type: bridge
  config:
    ipv4.address: 10.168.60.1/24
    ipv4.nat: "true"
    ipv6.address: none
storage_pools:
- name: default
  driver: dir
profiles:
- name: default
  devices:
    eth0: {name: eth0, network: lxdbr0, type: nic}
    root: {path: /, pool: default, type: disk}
YAML
/snap/bin/lxc launch images:alpine/3.22 edge-lxd-node-01 \
  -c limits.memory=4GiB -c security.nesting=true \
  -c security.syscalls.intercept.mknod=true -c security.syscalls.intercept.setxattr=true
/snap/bin/lxc exec edge-lxd-node-01 -- sh -ec '
  apk add --no-cache --repository https://dl-cdn.alpinelinux.org/alpine/v3.22/community \
    docker docker-cli-compose python3 curl mosquitto-clients
  rc-update add docker default
  rc-service docker start
  mkdir -p /root/otv6
'
/snap/bin/lxc config device add edge-lxd-node-01 http-api proxy \
  listen=tcp:127.0.0.1:8080 connect=tcp:127.0.0.1:8080
```

## 2. OpenNebula

В той же Ubuntu установите frontend и зарегистрируйте хост LXD через драйвер LXC. [miniONE](https://github.com/OpenNebula/minione)

```bash
curl -fL https://github.com/OpenNebula/minione/releases/latest/download/minione -o /tmp/minione
bash /tmp/minione --version 7.4 --frontend --db sqlite --force --yes
apt-get install -y --no-install-recommends opennebula-node-lxc
printf '127.0.0.1 edge-lxd-node-01\n' >> /etc/hosts
sudo -H -u oneadmin ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new edge-lxd-node-01 hostname
sudo -H -u oneadmin onehost create -i lxc -v lxc edge-lxd-node-01
sudo -H -u oneadmin onehost list
exit
```

Дождитесь состояния `on` у зарегистрированного хоста. LXD-узел и интерфейс OpenNebula работают внутри той же ВМ.

## 3. IoT-стек и прогон

На Mac из каталога `6/` скопируйте код и конфигурацию в LXD. Пароль создаётся в Edge-контейнере при первом запуске.

```bash
tar -cf - stack/compose.yml stack/mosquitto.conf stack/nginx.conf \
  scripts/enable-local-grant.py edge_sensor_emulator.py |
  limactl shell otv-lab6 sudo /snap/bin/lxc exec edge-lxd-node-01 -- \
    tar -xf - -C /root/otv6
limactl shell otv-lab6 sudo /snap/bin/lxc exec edge-lxd-node-01 -- sh -ec '
  cd /root/otv6/stack
  umask 077
  if [ ! -f .env ]; then
    python3 -c "import secrets; print(\"OR_ADMIN_PASSWORD=\" + secrets.token_hex(24))" > .env
  fi
  docker compose up -d --wait --wait-timeout 300
'
curl -fsS -o /dev/null http://localhost:8080/manager/
```

Соберите результаты в `.local/repro/`. Порядок проверок и цифры исходного прогона описаны в отчёте. [Инженерный отчёт](engineering_report.md)

```bash
set -o pipefail
mkdir -p .local/repro
limactl shell otv-lab6 sudo /snap/bin/lxc exec edge-lxd-node-01 -- sh -ec '
  cd /root/otv6
  set -a
  . ./stack/.env
  set +a
  python3 scripts/enable-local-grant.py
  python3 -u edge_sensor_emulator.py --output /root/otv6/results
' | tee .local/repro/edge_pipeline_metrics.log
limactl shell otv-lab6 sudo /snap/bin/lxc exec edge-lxd-node-01 -- \
  cat /root/otv6/results/openremote_ingest_report.json > .local/repro/openremote_ingest_report.json
limactl shell otv-lab6 sudo python3 - < scripts/capture_topology.py > .local/repro/topology_check.json
```

Для остановки используйте `limactl stop otv-lab6`.
