#!/usr/bin/env bash
set -euo pipefail

out=${1:?Укажи каталог для результатов}
bytes=${2:-8G}
mkdir -p "$out"

if [[ $(uname -s) == Darwin ]]; then
  listening() {
    /usr/sbin/lsof -nP -a -p "$server_pid" -iTCP:5209 -sTCP:LISTEN >/dev/null
  }
else
  listening() {
    ss -H -ltn 'sport = :5209' | grep -q '127\.0\.0\.1:5209'
  }
fi

iperf3 --server --one-off --bind 127.0.0.1 --port 5209 \
  --interval 0.1 --json > "$out/server.json" &
server_pid=$!
trap 'kill "$server_pid" 2>/dev/null || true' EXIT

for attempt in {1..100}; do
  if listening; then
    break
  fi
  kill -0 "$server_pid"
  sleep 0.02
done

iperf3 --client 127.0.0.1 --port 5209 --parallel 1 \
  --bytes "$bytes" --length 128K --interval 0.1 --json > "$out/client.json"

wait "$server_pid"
trap - EXIT
