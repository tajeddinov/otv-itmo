#!/usr/bin/env bash

cd "$(dirname "${BASH_SOURCE[0]}")/.."

nodes=(manager1 manager2 manager3 worker1 worker2)

host() {
  docker compose exec -T "$@"
}

node() {
  local service=$1
  shift
  host "$service" docker "$@"
}

wait_replicas() {
  local manager=$1 service=$2 expected=$3 actual
  for try in {1..120}; do
    actual=$(node "$manager" service ls --filter "name=$service" --format '{{.Replicas}}')
    if [ "$actual" = "$expected" ]; then
      return
    fi
    sleep 1
  done
  node "$manager" service ps --no-trunc "$service"
  printf 'Timed out waiting for %s replicas to be %s (last value: %s)\n' "$service" "$expected" "$actual" >&2
  return 1
}

first_task() {
  local service=$1 excluded=${2:-} member ids
  for member in "${nodes[@]}"; do
    if [ "$member" = "$excluded" ]; then
      continue
    fi
    ids=$(node "$member" ps --filter "label=com.docker.swarm.service.name=$service" --format '{{.ID}}' 2>/dev/null) || continue
    if [ -n "$ids" ]; then
      printf '%s %s\n' "$member" "${ids%%$'\n'*}"
      return
    fi
  done
  printf 'No running task for %s\n' "$service" >&2
  return 1
}

wait_update() {
  local manager=$1 service=$2 expected=$3 state
  for try in {1..120}; do
    state=$(node "$manager" service inspect "$service" --format '{{if .UpdateStatus}}{{.UpdateStatus.State}}{{end}}')
    if [ "$state" = "$expected" ]; then
      return
    fi
    case "$state" in
      paused|rollback_paused) return 1 ;;
    esac
    sleep 1
  done
  printf 'Timed out waiting for %s update state %s (last state: %s)\n' "$service" "$expected" "$state" >&2
  return 1
}
