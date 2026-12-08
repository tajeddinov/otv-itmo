#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/lib.sh"

node manager1 node ls
node manager1 stack services shop
node manager1 stack ps shop
node manager1 service inspect shop_frontend --format 'placement={{json .Spec.TaskTemplate.Placement}} update={{json .Spec.UpdateConfig}} rollback={{json .Spec.RollbackConfig}} ports={{json .Endpoint.Ports}} VIPs={{json .Endpoint.VirtualIPs}}'
printf '\n--- Responses through all five published endpoints ---\n'
for port in 18081 18082 18083 18084 18085; do
  printf 'ingress on macOS port=%s ' "$port"
  curl -fsS --max-time 6 "http://127.0.0.1:$port/"
done
for try in {1..6}; do
  printf 'manager3 routing mesh '
  curl -fsS --max-time 4 http://127.0.0.1:18083/health
done
test -z "$(node manager3 ps --filter label=com.docker.swarm.service.name=shop_frontend -q)"

read -r redis_node redis_id < <(first_task shop_redis)
read -r front_node front_id < <(first_task shop_frontend "$redis_node")
redis_ip=$(host "$redis_node" ip -4 -o addr show dev eth0 | awk '{sub(/\/.*/, "", $4); print $4}')
printf '\nfrontend=%s/%s redis=%s/%s redis_underlay=%s\n' "$front_node" "$front_id" "$redis_node" "$redis_id" "$redis_ip"
for network in ingress shop_backend shop_payments; do
  node "$front_node" network inspect "$network" --format 'name={{.Name}} id={{.Id}} driver={{.Driver}} opts={{json .Options}} ipam={{json .IPAM.Config}} peers={{json .Peers}}' 2>/dev/null ||
    node manager1 network inspect "$network" --format 'name={{.Name}} id={{.Id}} driver={{.Driver}} opts={{json .Options}} ipam={{json .IPAM.Config}}'
done
node "$front_node" inspect "$front_id" --format 'VFS task root={{json .GraphDriver}} networks={{json .NetworkSettings.Networks}}'
front_full_id=$(node "$front_node" inspect "$front_id" --format '{{.Id}}')
front_pid=$(node "$front_node" inspect "$front_id" --format '{{.State.Pid}}')
host "$front_node" sh -ec '
  layer=/var/lib/docker/image/vfs/layerdb/mounts/$1/mount-id
  printf "%s " "$layer"
  cat "$layer"
  printf "\n"
  root=/var/lib/docker/vfs/dir/$(cat "$layer")
  ls -ld "$root" "$root/app/frontend.py"
  awk '"'"'$5 == "/" { print }'"'"' "/proc/$2/mountinfo"
' sh "$front_full_id" "$front_pid"

printf '\n--- Embedded DNS and service VIP ---\n'
node "$front_node" exec "$front_id" cat /etc/resolv.conf
node "$front_node" exec "$front_id" python -c 'import socket; print("redis:", sorted({item[4][0] for item in socket.getaddrinfo("redis", 6379, socket.AF_INET)}))'
node manager1 service inspect shop_redis --format 'mode={{.Spec.EndpointSpec.Mode}} VIPs={{json .Endpoint.VirtualIPs}}'
printf '\n--- VXLAN kernel links and XFRM without keys on %s ---\n' "$front_node"
host "$front_node" sh -ec '
  for n in /var/run/docker/netns/*; do
    lines=$(nsenter --net="$n" ip -d -o link show type vxlan 2>/dev/null) || continue
    if [ -n "$lines" ]; then printf "%s %s\n" "$n" "$lines"; fi
  done
  ip xfrm state list nokeys
  ip -s xfrm policy
'
printf '\n--- Ingress DNAT and IPVS on manager3 (no frontend task) ---\n'
host manager3 iptables -t nat -S DOCKER-INGRESS
host manager3 nsenter --net=/var/run/docker/netns/ingress_sbox ipvsadm -Ln

temp=$(mktemp -d)
trap 'rm -r "$temp"' EXIT
host manager3 timeout 12 tcpdump -nn -vv -l -i eth0 -c 4 'udp port 4789' > "$temp/ingress" 2>&1 &
ingress_capture=$!
sleep 1
for try in {1..3}; do curl -fsS --max-time 4 http://127.0.0.1:18083/health; done
wait "$ingress_capture" || true
printf '\n--- Underlay capture of cross-node routing mesh ---\n'
cat "$temp/ingress"
grep -q 'VXLAN' "$temp/ingress"

host "$front_node" timeout 12 tcpdump -nn -vv -l -i eth0 -c 4 "host $redis_ip and ip proto 50" > "$temp/encrypted" 2>&1 &
backend_capture=$!
sleep 1
node "$front_node" exec "$front_id" python -c 'from redis import Redis; r=Redis(host="redis",socket_timeout=2); print("Redis PING:",r.ping(),"counter:",r.incr("shop:requests")); r.ping()'
wait "$backend_capture" || true
printf '\n--- Underlay capture of encrypted Redis traffic ---\n'
cat "$temp/encrypted"
grep -q 'ESP(' "$temp/encrypted"
