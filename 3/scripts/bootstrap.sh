#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/lib.sh"

if [ ! -s .local/images.tar ]; then
  bash scripts/build-images.sh
fi
docker compose build internals
docker compose up -d --no-build --wait
for member in "${nodes[@]}" internals; do
  host "$member" docker image load < .local/images.tar
done
if [ "$(node manager1 info --format '{{.Swarm.LocalNodeState}}')" = inactive ]; then
  node manager1 swarm init --advertise-addr 172.29.134.11 --data-path-addr 172.29.134.11 \
    --default-addr-pool 10.45.0.0/16 --default-addr-pool-mask-length 24 >/dev/null
fi
manager_token=$(node manager1 swarm join-token -q manager)
worker_token=$(node manager1 swarm join-token -q worker)

join() {
  local member=$1 ip=$2 token=$3
  if [ "$(node "$member" info --format '{{.Swarm.LocalNodeState}}')" = inactive ]; then
    node "$member" swarm join --token "$token" --advertise-addr "$ip" \
      --data-path-addr "$ip" 172.29.134.11:2377
  fi
}
join manager2 172.29.134.12 "$manager_token"
join manager3 172.29.134.13 "$manager_token"
join worker1 172.29.134.21 "$worker_token"
join worker2 172.29.134.22 "$worker_token"
unset manager_token worker_token

for member in "${nodes[@]}"; do
  case "$member" in
    manager1) zone=a; frontend=true ;;
    manager2) zone=b; frontend=true ;;
    manager3) zone=c; frontend=false ;;
    worker1) zone=d; frontend=true ;;
    worker2) zone=e; frontend=true ;;
  esac
  node manager1 node update --label-add "zone=$zone" --label-add "frontend=$frontend" "$member"
done
node manager1 node ls
for member in "${nodes[@]}" internals; do
  printf '%s ' "$member"
  node "$member" info --format 'driver={{.Driver}} engine={{.ServerVersion}} cgroup={{.CgroupVersion}}'
done
