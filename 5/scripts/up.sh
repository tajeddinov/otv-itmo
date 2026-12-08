#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

node=otv-lab5-minc
image=quay.io/minc-org/minc:4.19.0-okd-scos.17-arm64
mkdir -p .local
umask 077

if docker container inspect "$node" >/dev/null 2>&1; then
  test "$(docker inspect --format '{{index .Config.Labels "org.otv.lab"}}' "$node")" = 5
  docker start "$node" >/dev/null
else
  docker run -d --name "$node" --label org.otv.lab=5 --hostname 127.0.0.1.nip.io \
    --privileged --cgroupns=private --security-opt label=disable \
    --cpuset-cpus 2,3 --memory 5g --memory-swap 5g \
    -p 127.0.0.1:6443:6443 \
    -e WITH_KINDNET=1 -e EMBED_CONTAINER_IMAGES=1 -e WITH_OLM=1 \
    -e KUBECONFIG=/var/lib/microshift/resources/kubeadmin/kubeconfig \
    -v otv5-lab-cache:/host-container -v otv5-lab-graph:/var/lib/containers/storage \
    "$image" /sbin/init
fi

for attempt in {1..120}; do
  if docker exec "$node" systemctl is-active --quiet crio; then break; fi
  sleep 2
done
docker exec "$node" systemctl is-active crio

# These files are inside the dedicated MINC container.
docker exec -i "$node" sh -ec 'cat > /etc/crio/crio.conf.d/99-otv5-runtime.conf' <<'TOML'
[crio.runtime]
default_runtime = "runc"
[crio.runtime.runtimes.runc]
runtime_path = "/usr/bin/runc"
TOML
docker exec -i "$node" sh -ec 'cat > /etc/containers/storage.conf' <<'TOML'
[storage]
driver = "vfs"
graphroot = "/var/lib/containers/storage/otv5-vfs"
runroot = "/run/otv5-vfs"
TOML
docker exec "$node" systemctl restart crio
docker exec "$node" systemctl start microshift

config=/var/lib/microshift/resources/kubeadmin/kubeconfig
for attempt in {1..120}; do
  if docker exec "$node" test -s "$config"; then break; fi
  sleep 2
done
docker exec "$node" cat "$config" > .local/kubeconfig.new
test -s .local/kubeconfig.new
mv .local/kubeconfig.new .local/kubeconfig
export KUBECONFIG="$PWD/.local/kubeconfig"
for attempt in {1..120}; do
  if kubectl --request-timeout=3s get nodes -o name 2>/dev/null | grep -q '^node/'; then break; fi
  sleep 2
done
kubectl wait --for=condition=Ready node --all --timeout=240s
kubectl create namespace qos-lab --dry-run=client -o yaml | kubectl apply -f -
kubectl -n qos-lab wait --for=create serviceaccount/default --timeout=60s
kubectl -n qos-lab apply -f qos_manifests.yaml
kubectl -n qos-lab wait --for=condition=Ready pod -l app=qos-benchmark --timeout=240s

docker build --platform linux/arm64 -t otv-lab5-stress-ng:local -f scripts/stress.Dockerfile scripts
stress_container=$(docker create otv-lab5-stress-ng:local)
trap 'docker rm "$stress_container" >/dev/null' EXIT
docker exec "$node" mkdir -p /var/tmp/otv-lab5-stress
docker export "$stress_container" | docker exec -i "$node" tar -x -C /var/tmp/otv-lab5-stress
docker cp scripts/node-sampler.py "$node:/var/tmp/otv5-node-sampler.py"
kubectl -n qos-lab get pods -o custom-columns=NAME:.metadata.name,QOS:.status.qosClass,PHASE:.status.phase
