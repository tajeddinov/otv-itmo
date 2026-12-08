#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/lib.sh"
mode=${1:?use before or after}
case "$mode" in before|after) ;; *) exit 2 ;; esac

printf 'phase=%s\n' "$mode"
node manager1 stack services shop
for service in frontend payment-processor; do
  node manager1 service inspect "shop_$service" --format 'name={{.Spec.Name}} networks={{json .Spec.TaskTemplate.Networks}} ports={{json .Endpoint.Ports}} labels={{json .Spec.TaskTemplate.ContainerSpec.Labels}}'
done
for network in backend payments; do
  node manager1 network inspect "shop_$network" --format 'name={{.Name}} id={{.Id}} internal={{.Internal}} options={{json .Options}}' 2>/dev/null || true
done
read -r frontend_node frontend_id < <(first_task shop_frontend)
read -r payment_node payment_id < <(first_task shop_payment-processor "$frontend_node")
if [ "$mode" = before ]; then
  payment_network=shop_backend
else
  payment_network=shop_payments
fi
payment_ip=$(node "$payment_node" inspect "$payment_id" --format '{{range $k, $v := .NetworkSettings.Networks}}{{if eq $k "'"$payment_network"'"}}{{$v.IPAddress}}{{end}}{{end}}')
test -n "$payment_ip"
printf 'frontend=%s/%s payment=%s/%s payment_ip=%s\n' "$frontend_node" "$frontend_id" "$payment_node" "$payment_id" "$payment_ip"
node "$frontend_node" exec -i "$frontend_id" python - "$mode" "$payment_ip" <<'PY'
import socket
import sys
from urllib.error import HTTPError
from urllib.request import ProxyHandler, build_opener

mode, ip = sys.argv[1:]
client = build_opener(ProxyHandler({}))
resolve = socket.getaddrinfo("redis", 6379, family=socket.AF_INET)
print("redis DNS:", sorted({item[4][0] for item in resolve}))
for host in ("payment-processor", ip):
    url = f"http://{host}:5001/health"
    try:
        with client.open(url, timeout=2) as response:
            print(f"{url}: HTTP {response.status}", response.read().decode().strip())
    except HTTPError as error:
        raise SystemExit(f"{url}: unexpected HTTP response {error.code}") from error
    except OSError as error:
        print(f"{url}: {type(error).__name__}: {error}")
        if mode == "before":
            raise
    else:
        if mode == "after":
            raise SystemExit("Payment stub was reachable from an unrelated overlay")
PY
node "$payment_node" exec "$payment_id" python -c 'from urllib.request import urlopen; r=urlopen("http://127.0.0.1:5001/health", timeout=2); print("Payment local health:", r.status, r.read().decode().strip())'
