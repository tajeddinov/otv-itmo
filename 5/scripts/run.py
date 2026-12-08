import json
import shlex
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

LOCAL = Path(__file__).resolve().parents[1] / ".local"
CLUSTER = ["kubectl", "--kubeconfig", str(LOCAL / "kubeconfig")]
LAB = CLUSTER + ["-n", "qos-lab"]
NODE = ["docker", "exec", "otv-lab5-minc"]
STRESS_DIR = "/var/tmp/otv-lab5-stress"
STRESS = NODE + [
    f"{STRESS_DIR}/lib/ld-musl-aarch64.so.1",
    "--library-path", f"{STRESS_DIR}/lib:{STRESS_DIR}/usr/lib",
    f"{STRESS_DIR}/usr/bin/stress-ng",
]
PODS = {
    f"qos-{qos.lower()}-pod": qos for qos in ("Guaranteed", "Burstable", "BestEffort")
}


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def execute(*command, timeout=20):
    result = subprocess.run(command, text=True, capture_output=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(f"{shlex.join(command)} returned {result.returncode}: {result.stdout}{result.stderr}")
    return result.stdout


def dump(*command, timeout=20):
    print("$", shlex.join(command), flush=True)
    out = execute(*command, timeout=timeout)
    print(out.rstrip(), flush=True)
    return out


def node_sample():
    query = (
        'for f in cpu.stat cpu.max cpuset.cpus.effective cpu.pressure memory.current '
        'memory.max memory.events memory.pressure memory.stat; do printf "\\n[%s]\\n" "$f"; '
        'cat "/sys/fs/cgroup/$f"; done; '
        'printf "\\n[uptime]\\n"; cat /proc/uptime; '
        'printf "\\n[meminfo]\\n"; grep -E "^(MemTotal|MemAvailable|SwapTotal):" /proc/meminfo'
    )
    out = execute(*NODE, "sh", "-ec", query)
    blocks = {}
    for block in out.strip().split("\n["):
        name, values = block.lstrip("[").split("]\n", 1)
        blocks[name] = values.strip()
    return {"utc": timestamp(), "epoch": time.time(), "cgroup": blocks}


def flat_stats(lines):
    return dict((key, int(value)) for key, value in (line.split() for line in lines.splitlines()))


def psi_total(lines, kind):
    data = next(line for line in lines.splitlines() if line.startswith(f"{kind} "))
    return int(data.rsplit("total=", 1)[1])


def run_phase(name, duration, stress_args=()):
    print(f"\n{timestamp()} START {name} planned workload={duration}s", flush=True)
    if stress_args:
        print(f"{timestamp()} START: CPU stress test initiated.", flush=True)
        if "--vm" in stress_args:
            print(f"{timestamp()} START: Memory stress test initiated.", flush=True)
    begin = time.time() + 10
    results, stress_output, stress_process = {}, None, None
    streams = {}
    sampler = None
    with tempfile.TemporaryDirectory(dir=LOCAL) as temporary:
        progress = Path(temporary)
        try:
            for pod in PODS:
                command = LAB + ["exec", pod, "--", "python3", "/bench/load_generator.py", name, str(begin), str(duration)]
                print("$", shlex.join(command), flush=True)
                log = progress / f"{pod}.log"
                with log.open("w") as stream:
                    process = subprocess.Popen(command, text=True, stdout=stream, stderr=subprocess.STDOUT)
                streams[pod] = (process, log)

            sample_path = progress / "node.ndjson"
            sample_command = NODE + ["python3", "/var/tmp/otv5-node-sampler.py", str(begin), str(duration)]
            print("$", shlex.join(sample_command), flush=True)
            with sample_path.open("w") as stream:
                sampler = subprocess.Popen(sample_command, text=True, stdout=stream, stderr=subprocess.STDOUT)

            if stress_args:
                time.sleep(3)
                stress_output = progress / "stress-ng.log"
                command = STRESS + list(stress_args) + ["--timeout", f"{duration + 11}s", "--metrics-brief"]
                print("$", shlex.join(command), flush=True)
                with stress_output.open("w") as stream:
                    stress_process = subprocess.Popen(command, text=True, stdout=stream, stderr=subprocess.STDOUT)

            for process, _ in streams.values():
                process.wait(timeout=duration + 36)
            sample_code = sampler.wait(timeout=25)
            sample_raw = sample_path.read_text()
            if sample_code:
                raise RuntimeError(f"Node sampler exited {sample_code}: {sample_raw}")
            node_records = [json.loads(line) for line in sample_raw.splitlines()]
            for sample in node_records:
                print("NODE_SAMPLE " + json.dumps(sample), flush=True)
            end_sample = node_records[-1]
            for pod, (process, log) in streams.items():
                raw = log.read_text()
                print(f"{timestamp()} {pod} exit={process.returncode}\n{raw.rstrip()}", flush=True)
                if process.returncode:
                    raise RuntimeError(f"Workload failed for {pod}")
                if not raw.strip():
                    raise RuntimeError(f"Workload produced no result for {pod}")
                result = json.loads(raw.strip().splitlines()[-1])
                assert result["pod"] == pod and result["completed_tasks"] > 0
                assert abs(result["seconds_from_planned_start"]) <= 1.5, result
                results[pod] = result

            if stress_process:
                code = stress_process.wait(timeout=25)
                print(f"{timestamp()} stress-ng exit={code}\n{stress_output.read_text().rstrip()}", flush=True)
                if code:
                    raise RuntimeError(f"stress-ng exited {code}")
                print(f"{timestamp()} STOP: CPU stress test completed.", flush=True)
                if "--vm" in stress_args:
                    print(f"{timestamp()} STOP: Memory stress test completed.", flush=True)
            assert len(node_records) > 1
            start_sample = node_records[0]
            elapsed = end_sample["monotonic"] - start_sample["monotonic"]
            old = start_sample["cgroup"]
            new = end_sample["cgroup"]
            cpu_seconds = (flat_stats(new["cpu.stat"])["usage_usec"] - flat_stats(old["cpu.stat"])["usage_usec"]) / 1e6
            pressure = {
                "elapsed_sample_window_sec": elapsed,
                "effective_cpu_set": new["cpuset.cpus.effective"],
                "mean_used_cores": cpu_seconds / elapsed,
                "peak_memory_current_bytes": max(int(item["cgroup"]["memory.current"]) for item in node_records),
                "peak_anonymous_memory_bytes": max(flat_stats(item["cgroup"]["memory.stat"])["anon"] for item in node_records),
                "memory_limit_bytes": int(new["memory.max"]),
                "cpu_pressure_some_percent": 100 * (psi_total(new["cpu.pressure"], "some") - psi_total(old["cpu.pressure"], "some")) / (1e6 * elapsed),
                "peak_cpu_pressure_avg10_percent": max(float(item["cgroup"]["cpu.pressure"].split()[1].split("=")[1]) for item in node_records),
                "memory_pressure_some_percent": 100 * (psi_total(new["memory.pressure"], "some") - psi_total(old["memory.pressure"], "some")) / (1e6 * elapsed),
                "memory_events_delta": {
                    key: value - flat_stats(old["memory.events"]).get(key, 0)
                    for key, value in flat_stats(new["memory.events"]).items()
                },
            }
            print("NODE_PHASE_RESULT " + json.dumps(pressure), flush=True)
            print(f"{timestamp()} STOP {name}", flush=True)
            return {"pod_metrics": results, "node_metrics": pressure}
        finally:
            for process, _ in streams.values():
                if process.poll() is None:
                    process.terminate()
            if stress_process and stress_process.poll() is None:
                stress_process.terminate()
            if sampler and sampler.poll() is None:
                sampler.terminate()


dump(*CLUSTER, "get", "nodes", "-o", "wide")
dump(*CLUSTER, "version")
dump(*LAB, "get", "pods", "-o", "custom-columns=NAME:.metadata.name,QOS:.status.qosClass,PHASE:.status.phase,CPU:.spec.containers[0].resources.requests.cpu")
dump(*STRESS, "--version")
before = json.loads(execute(*LAB, "get", "pods", "-l", "app=qos-benchmark", "-o", "json"))
assert {item["metadata"]["name"]: item["status"]["qosClass"] for item in before["items"]} == PODS
assert all(item["status"]["phase"] == "Running" for item in before["items"])

base_node = node_sample()["cgroup"]
assert base_node["cpuset.cpus.effective"] == "2-3", base_node
base_memory = flat_stats(base_node["memory.stat"])
assert base_memory["anon"] + base_memory.get("kernel", 0) + 2 * 1024**3 < int(base_node["memory.max"]), base_node

phases = {
    "baseline": run_phase("baseline", 30),
    "cpu_pressure": run_phase("cpu_pressure", 35, ("--cpu", "4", "--cpu-method", "int64")),
    "cpu_memory_pressure": run_phase(
        "cpu_memory_pressure", 35,
        ("--cpu", "4", "--cpu-method", "int64", "--vm", "1", "--vm-bytes", "1024M", "--vm-keep"),
    ),
}
dump(*LAB, "get", "pods", "-o", "wide")
dump(*LAB, "describe", "pods", "-l", "app=qos-benchmark")
dump(*LAB, "get", "events", "--sort-by=.lastTimestamp")
dump(*CLUSTER, "get", "nodes", "-o", "wide")
after = json.loads(execute(*LAB, "get", "pods", "-l", "app=qos-benchmark", "-o", "json"))
nodes = json.loads(execute(*CLUSTER, "get", "nodes", "-o", "json"))
(LOCAL / "experiment-data.json").write_text(json.dumps({
    "phases": phases, "pods_before": before, "pods_after": after, "node_final": nodes,
}, indent=2) + "\n")
print(f"{timestamp()} END experiment", flush=True)
