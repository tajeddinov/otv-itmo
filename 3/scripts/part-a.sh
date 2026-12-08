#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/lib.sh"

cid=$(node internals run -d --cpus=0.75 --memory=256m yourrepo/flask-counter:v1 sleep 3600)
trap 'node internals rm -f "$cid" >/dev/null' EXIT
pid=$(node internals inspect --format '{{.State.Pid}}' "$cid")
host internals bash -se -- "$cid" "$pid" <<'LINUX'
set -o pipefail
cid=$1
pid=$2
printf 'container=%s pid=%s\n' "$cid" "$pid"
docker info --format 'driver={{.Driver}} driver_status={{json .DriverStatus}} kernel={{.KernelVersion}} cgroup={{.CgroupVersion}}'
printf '\n--- Namespaces ---\n'
for ns in cgroup ipc mnt net pid user uts; do
  printf '%-8s container=%s daemon-shell=%s\n' "$ns" \
    "$(readlink "/proc/$pid/ns/$ns")" "$(readlink "/proc/$$/ns/$ns")"
done
grep -E '^(Name|Pid|PPid|NSpid):' "/proc/$pid/status"
ps -o pid,ppid,comm,args -p "$pid" -p "$(awk '/^PPid:/{print $2}' "/proc/$pid/status")"

printf '\n--- cgroup v2 and live limits ---\n'
cat "/proc/$pid/cgroup"
cg=/sys/fs/cgroup$(awk -F: '$1 == 0 {print $3}' "/proc/$pid/cgroup")
test -f "$cg/cpu.max" && test -f "$cg/memory.max"
printf 'cgroup_path=%s\n' "$cg"
start=$(awk '{print $22}' "/proc/$pid/stat")
cpu_before=$(cat "$cg/cpu.max")
memory_before=$(cat "$cg/memory.max")
measure() {
  printf '\n%s\n' "$1"
  printf 'outside cpu.max=%s memory.max=%s\n' "$(cat "$cg/cpu.max")" "$(cat "$cg/memory.max")"
  docker exec "$cid" sh -ec '
    printf "inside cpu.max=%s memory.max=%s\n" "$(cat /sys/fs/cgroup/cpu.max)" "$(cat /sys/fs/cgroup/memory.max)"
  '
  printf '%s\n' 'cpu.stat before'
  cat "$cg/cpu.stat"
  docker exec "$cid" sh -ec 'yes >/dev/null & load=$!; sleep 3; kill "$load"; wait "$load" || true'
  printf '%s\n' 'cpu.stat after'
  cat "$cg/cpu.stat"
}
measure 'configured 0.75 CPU and 256 MiB'
printf '%s\n' '25000 100000' > "$cg/cpu.max"
printf '%s\n' 134217728 > "$cg/memory.max"
measure 'written directly to cgroupfs: 0.25 CPU and 128 MiB'
test "$(docker inspect --format '{{.State.Pid}}' "$cid")" = "$pid"
test "$(awk '{print $22}' "/proc/$pid/stat")" = "$start"
printf 'same_container=%s same_pid=%s start_ticks=%s\n' "$cid" "$pid" "$start"
docker inspect --format 'daemon configuration: NanoCpus={{.HostConfig.NanoCpus}} Memory={{.HostConfig.Memory}}' "$cid"
printf '%s\n' "$cpu_before" > "$cg/cpu.max"
printf '%s\n' "$memory_before" > "$cg/memory.max"

printf '\n--- overlay2 mount and copy-up ---\n'
root_mount=$(awk '$5 == "/" && / - overlay / {print; exit}' "/proc/$pid/mountinfo")
test -n "$root_mount"
printf '%s\n' "$root_mount"
opts=${root_mount##* }
upper=$(printf '%s\n' "$opts" | tr ',' '\n' | sed -n 's/^upperdir=//p')
lower=$(printf '%s\n' "$opts" | tr ',' '\n' | sed -n 's/^lowerdir=//p')
work=$(printf '%s\n' "$opts" | tr ',' '\n' | sed -n 's/^workdir=//p')
merged=$(dirname "$upper")/merged
printf 'upper=%s\nwork=%s\nmerged=%s\n' "$upper" "$work" "$merged"
findmnt -n -T "$merged" -o TARGET,FSTYPE
IFS=: read -r -a lowers <<< "$lower"
source_file=
for layer in "${lowers[@]}"; do
  if [ -f "$layer/app/frontend.py" ]; then
    source_file=$layer/app/frontend.py
    break
  fi
done
test -n "$source_file"
test ! -e "$upper/app/frontend.py"
printf 'before copy-up: lower and merged hashes\n'
sha256sum "$source_file" "$merged/app/frontend.py"
docker exec "$cid" sh -ec 'echo "# lab3 copy-up probe" >> /app/frontend.py'
printf 'after copy-up: lower, upper and merged hashes\n'
sha256sum "$source_file" "$upper/app/frontend.py" "$merged/app/frontend.py"

printf '\n--- veth -> bridge -> NAT -> underlay ---\n'
peer=$(docker exec "$cid" cat /sys/class/net/eth0/iflink)
veth=$(ip -o link show | awk -F': ' -v peer_id="$peer" '$1 == peer_id {split($2, parts, "@"); print parts[1]}')
test -n "$veth"
printf 'peer_ifindex=%s veth=%s\n' "$peer" "$veth"
nsenter -t "$pid" -n ip -br addr
nsenter -t "$pid" -n ip route
ip -d link show "$veth"
bridge link show dev "$veth"
ip route
iptables --version
iptables -S
iptables -t nat -S
iptables -t nat -nvL POSTROUTING
dir=$(mktemp -d)
trap 'rm -r "$dir"' EXIT
captures=()
for iface in "$veth" docker0 eth0; do
  timeout 8 tcpdump -nn -l -i "$iface" -c 4 'host 172.29.134.40 and tcp port 9000' > "$dir/$iface" 2>&1 &
  captures+=("$!")
done
sleep 1
docker exec "$cid" wget -T 5 -qO- http://172.29.134.40:9000/
for capture in "${captures[@]}"; do
  wait "$capture"
done
for iface in "$veth" docker0 eth0; do
  printf '\nCapture on %s\n' "$iface"
  cat "$dir/$iface"
done
iptables -t nat -nvL POSTROUTING
if docker exec "$cid" wget -T 6 -qO /dev/null https://example.com/; then
  printf 'HTTPS example.com from inner container: OK\n'
else
  printf 'HTTPS example.com unavailable in this run; measured packet path ends at the test HTTP node.\n'
fi
LINUX
