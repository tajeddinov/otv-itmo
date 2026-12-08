#!/usr/bin/env python3
"""Run timed failure and update trials against the lab Compose project."""

import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANAGERS = ("manager1", "manager2", "manager3")
PORTS = dict(zip((*MANAGERS, "worker1", "worker2"), range(18081, 18086)))
FRONTEND = "shop_frontend"
REDIS = "shop_redis"
START = time.monotonic()


def record(message):
    utc = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    print(f"{utc} +{time.monotonic() - START:.3f}s {message}", flush=True)


def compose(*args, timeout=10, check=True):
    command = ["docker", "compose", *args]
    try:
        result = subprocess.run(
            command, cwd=ROOT, text=True, capture_output=True, timeout=timeout
        )
    except subprocess.TimeoutExpired:
        if check:
            raise
        return None, f"command timed out after {timeout}s"
    if check and result.returncode:
        raise RuntimeError(f"{' '.join(command)}: {result.stderr.strip()}")
    output = result.stdout.strip() if result.returncode == 0 else result.stderr.strip()
    return result.returncode, output


def docker(node, *args, **options):
    return compose("exec", "-T", node, "docker", *args, **options)


def http(node, path):
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{PORTS[node]}{path}", timeout=1.5
        ) as result:
            return result.status, result.read().decode().strip()
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode().strip()
    except (OSError, TimeoutError) as error:
        return None, str(error)


def active_tasks(manager, service):
    output = docker(
        manager, "service", "ps", "--no-trunc", "--filter", "desired-state=running",
        "--format", "{{json .}}", service,
    )[1]
    return [json.loads(line) for line in output.splitlines()]


def status_rows(tasks):
    return [
        (row["ID"], row["Name"], row["Node"], row["CurrentState"].split()[0])
        for row in tasks
    ]


def await_condition(predicate, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        result = predicate()
        if result:
            return result
        time.sleep(1)
    raise RuntimeError(f"condition timed out after {seconds}s")


def kill(node):
    record(f"docker compose kill -s SIGKILL {node}")
    start = time.monotonic()
    _, output = compose("kill", "-s", "SIGKILL", node)
    record(f"confirmed kill of {node} {output}")
    return start


def restore(*nodes):
    args = ("up", "-d", "--no-deps", "--force-recreate", "--no-build", *nodes)
    record(f"docker compose {' '.join(args)} (retains each node's Docker data volume)")
    compose(*args, timeout=30)


def wait_ready(manager, target):
    def ready():
        code, output = docker(
            manager, "node", "inspect", target, "--format", "{{.Status.State}}",
            timeout=4, check=False,
        )
        return code == 0 and output == "ready"

    await_condition(ready, 90)
    record(f"node {target} state=ready")


def worker_trial():
    manager = "manager1"
    original_redis = active_tasks(manager, REDIS)[0]
    target = original_redis["Node"]
    workers = ("worker1", "worker2")
    if target not in workers:
        raise RuntimeError(f"Redis is not on a configured worker: {target}")
    front_workers = {
        row["Node"] for row in active_tasks(manager, FRONTEND)
        if row["Node"] in workers and row["CurrentState"].startswith("Running")
    }
    if target not in front_workers:
        if not front_workers:
            raise RuntimeError("Worker trial needs a frontend replica on a worker")
        record(f"preparing a joint failure of one frontend replica and Redis: drain {target}")
        docker(manager, "node", "update", "--availability", "drain", target)
        try:
            def relocated():
                tasks = active_tasks(manager, REDIS)
                return next((
                    row for row in tasks if row["Node"] in front_workers
                    and row["CurrentState"].startswith("Running")
                ), None)

            original_redis = await_condition(relocated, 60)
        finally:
            docker(manager, "node", "update", "--availability", "active", target)
            record(f"restored {target} to Active before the timed failure")
        target = original_redis["Node"]

    await_condition(lambda: http("manager3", "/")[0] == 200, 20)
    originals = {
        name: status_rows(active_tasks(manager, name)) for name in (FRONTEND, REDIS)
    }
    for service, tasks in originals.items():
        record(f"baseline {service} {tasks!r}")
    initial_http = http("manager3", "/")
    record(f"baseline HTTP through manager3 {initial_http!r}")
    assert initial_http[0] == 200, initial_http
    last_sample = None
    first_failure = None
    first_recovery = None
    moments = {}
    started = time.monotonic()

    def sample():
        nonlocal last_sample, first_failure, first_recovery
        state = docker(manager, "node", "inspect", target, "--format", "{{.Status.State}}")[1]
        frontend = status_rows(active_tasks(manager, FRONTEND))
        redis = status_rows(active_tasks(manager, REDIS))
        code, body = http("manager3", "/")
        elapsed = time.monotonic() - started
        snapshot = (state, frontend, redis, code)
        if snapshot != last_sample:
            record(f"worker_t={elapsed:.3f}s node={target}:{state} frontend={frontend!r} redis={redis!r} HTTP={code} {body}")
            last_sample = snapshot
        if code != 200 and first_failure is None:
            first_failure = elapsed
        if code == 200 and first_failure is not None and first_recovery is None:
            first_recovery = elapsed
        if state == "down":
            moments.setdefault("node_down", elapsed)
        if len(frontend) == 3 and all(row[3] == "Running" and row[2] != target for row in frontend):
            moments.setdefault("frontend_3_of_3", elapsed)
        if any(row[0] != original_redis["ID"] and row[3] == "Running" and row[2] != target for row in redis):
            moments.setdefault("redis_replacement_running", elapsed)
        return len(moments) == 3 and code == 200

    try:
        started = kill(target)
        await_condition(sample, 110)
        record(f"worker timings seconds={json.dumps(moments)} first_failed_http={first_failure} first_recovered_http={first_recovery}")
        for service in (FRONTEND, REDIS):
            record(f"final task history {service}\n{docker(manager, 'service', 'ps', '--no-trunc', service)[1]}")
    finally:
        restore(target)
        wait_ready(manager, target)


def manager_rows(manager):
    return docker(
        manager, "node", "ls", "--filter", "role=manager",
        "--format", "{{.Hostname}} {{.Status}} {{.ManagerStatus}}", timeout=4,
        check=False,
    )


def leader(output):
    return next((row.split()[0] for row in output.splitlines() if row.endswith(" Leader")), None)


def await_leader(manager, old_leader=None):
    last = None

    def poll():
        nonlocal last
        result = manager_rows(manager)
        if result != last:
            record(f"manager status from {manager} exit={result[0]}\n{result[1]}")
            last = result
        current = leader(result[1]) if result[0] == 0 else None
        return current if current and current != old_leader else None

    return await_condition(poll, 90)


def manager_trial():
    stopped = []
    original = await_leader("manager1")
    survivors = [node for node in MANAGERS if node != original]
    try:
        stopped.append(original)
        first = kill(original)
        new_leader = await_leader(survivors[0], original)
        record(f"elected {new_leader} after {time.monotonic() - first:.3f}s; reachable managers=2/3")
        record(f"services with quorum\n{docker(new_leader, 'service', 'ls')[1]}")
        for attempt in range(3):
            status = http(survivors[0], "/")
            record(f"HTTP with two managers attempt={attempt + 1} {status!r}")

        last_manager = next(node for node in survivors if node != new_leader)
        stopped.append(new_leader)
        second = kill(new_leader)
        for args in (("node", "ls"), ("service", "ls")):
            code, output = docker(last_manager, *args, timeout=7, check=False)
            record(f"quorum_t={time.monotonic() - second:.3f}s {last_manager} docker {' '.join(args)} exit={code}\n{output}")
            assert code != 0, output
        for member in (last_manager, "worker1", "worker2"):
            _, output = docker(member, "ps", "--format", "{{.ID}} {{.Names}} {{.Status}}")
            record(f"running tasks from {member}\n{output}")
            for attempt in range(3):
                response = http(member, "/")
                record(f"HTTP through {member} without quorum attempt={attempt + 1} {response!r}")

        restore(original)
        restored_at = time.monotonic()
        current = await_leader(last_manager)
        record(f"control plane restored leader={current} {time.monotonic() - restored_at:.3f}s after recreate returned")
        restore(new_leader)
        for member in MANAGERS:
            wait_ready(last_manager, member)
        record(f"managers after rejoin\n{manager_rows(last_manager)[1]}")
        stopped.clear()
    finally:
        if stopped:
            restore(*stopped)


def image_trial(tag, expected_state, expected_version):
    manager = "manager1"
    image = f"yourrepo/flask-counter:{tag}"
    last = None
    record(f"docker service update --detach --no-resolve-image --image {image} {FRONTEND}")
    start = time.monotonic()
    record(docker(manager, "service", "update", "--detach", "--no-resolve-image",
                  "--image", image, FRONTEND)[1])

    def poll():
        nonlocal last
        _, raw = docker(
            manager, "service", "inspect", "--format",
            "{{.Spec.TaskTemplate.ContainerSpec.Image}} {{json .UpdateStatus}}", FRONTEND,
        )
        current_image, update = raw.split(" ", 1)
        state = json.loads(update)
        tasks = status_rows(active_tasks(manager, FRONTEND))
        code, body = http("manager3", "/health")
        version = json.loads(body).get("version") if code == 200 else None
        snapshot = current_image, state, tasks, code, version
        if snapshot != last:
            record(f"update_t={time.monotonic() - start:.3f}s {raw} tasks={tasks!r} HTTP={code} version={version}")
            last = snapshot
        if state and state["State"] in ("paused", "rollback_paused"):
            raise RuntimeError(raw)
        return (
            state and state["State"] == expected_state and version == expected_version
            and len(tasks) == 3 and all(row[3] == "Running" for row in tasks)
        )

    await_condition(poll, 100)
    record(f"update result={expected_state} seconds={time.monotonic() - start:.3f}")
    record(f"task history\n{docker(manager, 'service', 'ps', '--no-trunc', FRONTEND)[1]}")
    for member in MANAGERS:
        result = http(member, "/health")
        record(f"HTTP {member} {result!r}")
        assert result[0] == 200 and json.loads(result[1])["version"] == expected_version


def rolling_trial():
    record(docker(
        "manager1", "service", "inspect", "--format",
        "update={{json .Spec.UpdateConfig}} rollback={{json .Spec.RollbackConfig}}", FRONTEND,
    )[1])
    image_trial("v2", "completed", "v2")
    image_trial("v3-broken", "rollback_completed", "v2")


if __name__ == "__main__":
    trials = {"worker": worker_trial, "manager": manager_trial, "rolling": rolling_trial}
    if len(sys.argv) != 2 or sys.argv[1] not in trials:
        sys.exit("Usage: python3 scripts/part-c.py {worker|manager|rolling}")
    trials[sys.argv[1]]()
