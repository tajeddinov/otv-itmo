# Health Probes в k3s

Для запуска нужны Docker, `kubectl`, Python 3 и `k3d`. Стенд использует образ `rancher/k3s:v1.36.6-k3s1` и отдельный kubeconfig. [Релиз k3d v5.9.0](https://github.com/k3d-io/k3d/releases/tag/v5.9.0)

## Подготовка

```bash
mkdir -p .local
k3d cluster create otv-probes-409659 \
  --image rancher/k3s:v1.36.6-k3s1 --api-port 127.0.0.1:6555 \
  --no-lb --wait --timeout 120s \
  --kubeconfig-update-default=false --kubeconfig-switch-context=false \
  --k3s-arg '--disable=traefik,servicelb,metrics-server,local-storage@server:0'
k3d kubeconfig get otv-probes-409659 > .local/kubeconfig
export KUBECONFIG="$PWD/.local/kubeconfig"
kubectl create namespace probe-lab
kubectl -n probe-lab wait --for=create serviceaccount/default --timeout=60s
kubectl -n probe-lab run probe-client --image=busybox:1.36 --restart=Never -- sleep 3600
kubectl -n probe-lab wait --for=condition=Ready pod/probe-client --timeout=120s
```

## Два прогона

Сборщик отключает `db-service` на 145 секунд и сохраняет состояния Pod, EndpointSlice и события. Во втором прогоне он также восстанавливает зависимость и проверяет возврат трафика.

```bash
kubectl -n probe-lab apply -f broken_manifest.yaml
kubectl -n probe-lab expose deployment/web-app --port=8080
kubectl -n probe-lab rollout status deploy/db-service --timeout=120s
kubectl -n probe-lab rollout status deploy/web-app --timeout=120s
python3 probe-run.py broken > .local/broken-run.log

kubectl -n probe-lab delete -f broken_manifest.yaml --wait=true
kubectl -n probe-lab delete service/web-app
kubectl -n probe-lab wait --for=delete pod -l app=probe-demo --timeout=90s
kubectl -n probe-lab apply -f fixed_manifest.yaml
kubectl -n probe-lab rollout status deploy/db-service --timeout=120s
kubectl -n probe-lab rollout status deploy/web-app --timeout=120s
python3 probe-run.py fixed > .local/fixed-run.log
```

Когда стенд больше не нужен, остановите его командой `k3d cluster stop otv-probes-409659`. Исходные манифесты, собранные доказательства и результат замеров находятся в отчёте. [Инженерный отчёт](engineering_report.md)
