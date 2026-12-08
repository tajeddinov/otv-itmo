import argparse
import json
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

parser = argparse.ArgumentParser(description="Observe a database outage in the dedicated probe lab.")
parser.add_argument("scenario", choices=("broken", "fixed"))
parser.add_argument("--duration", type=int, default=145, help="Observation time in seconds (default: 145)")
options = parser.parse_args()
ROOT = Path(__file__).resolve().parent / ".local"
KUBECTL = ["kubectl", "--kubeconfig", str(ROOT / "kubeconfig"), "-n", "probe-lab"]
SCENARIO = options.scenario
DURATION = options.duration


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def run(*args, check=True):
    result = subprocess.run(
        KUBECTL + list(args), text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        timeout=15, check=False,
    )
    if check and result.returncode != 0:
        raise RuntimeError(f"kubectl {' '.join(args)}: {result.stdout.strip()}")
    return result


def log(message):
    print(f"{utc()} {message}", flush=True)


def dump(*args, check=True):
    log("$ kubectl " + " ".join(args))
    result = run(*args, check=check)
    print(result.stdout.rstrip(), flush=True)
    if result.returncode:
        log(f"exit={result.returncode}")
    return result


def snapshot():
    resources = json.loads(run("get", "pods,endpointslices", "-o", "json").stdout)["items"]
    webs = {}
    endpoints = {"db-service": {}, "web-app": {}}
    for item in resources:
        meta = item["metadata"]
        labels = meta.get("labels", {})
        if item["kind"] == "Pod" and labels.get("app") == "probe-demo":
            status = item["status"]
            container = status["containerStatuses"][0]
            kind, current = next(iter(container["state"].items()))
            webs[meta["name"]] = {
                "pod_uid": meta["uid"],
                "ready": container["ready"],
                "restarts": container["restartCount"],
                "state": kind,
                "reason": current.get("reason"),
                "running_since": current.get("startedAt"),
                "previous": container["lastState"].get("terminated", {}),
            }
        if item["kind"] == "EndpointSlice":
            service = labels.get("kubernetes.io/service-name")
            if service in endpoints:
                for endpoint in item.get("endpoints") or []:
                    name = endpoint.get("targetRef", {}).get("name") or endpoint["addresses"][0]
                    endpoints[service][name] = endpoint["conditions"]
    return webs, endpoints


def summarize(data):
    webs, endpoints = data
    return {
        "web": webs,
        "endpoint_ready": {
            svc: sorted(name for name, status in targets.items() if status.get("ready"))
            for svc, targets in endpoints.items()
        },
        "endpoints": endpoints,
    }


def ready_count(data, service):
    return sum(v.get("ready") is True for v in data[1][service].values())


def start_watch(path, *args):
    stream = path.open("w")
    proc = subprocess.Popen(KUBECTL + list(args), stdout=stream, stderr=subprocess.STDOUT)
    stream.close()
    return proc


def stop_watch(proc):
    proc.terminate()
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


for attempt in range(20):
    initial = snapshot()
    ready = len(initial[0]) == 2 and all(
        pod["ready"] and pod["restarts"] == 0 for pod in initial[0].values()
    )
    if ready and ready_count(initial, "db-service") == 1 and ready_count(initial, "web-app") == 2:
        break
    time.sleep(1)
else:
    raise RuntimeError(f"Pods and service endpoints did not become ready: {initial}")
log(f"Сценарий {SCENARIO}, окно наблюдения={DURATION}s")
dump("get", "pods,svc,endpointslices", "-o", "wide")
dump("exec", "pod/probe-client", "--", "wget", "-q", "-S", "-T", "2", "-O", "/dev/null", "http://db-service:80/")
if SCENARIO == "fixed":
    dump("exec", "pod/probe-client", "--", "wget", "-q", "-S", "-T", "2", "-O", "-", "http://web-app:8080/")

pod_watch = ROOT / f"{SCENARIO}-kubectl-watch.log"
watch = start_watch(pod_watch, "get", "pods", "-w", "-o", "wide")
try:
    log("Инъекция: $ kubectl scale deploy/db-service --replicas=0")
    test_start = time.monotonic()
    injected_utc = utc()
    print(run("scale", "deploy/db-service", "--replicas=0").stdout.rstrip(), flush=True)
    log(f"Injection timestamp: {injected_utc}")
    last = None
    while True:
        sample = snapshot()
        elapsed = time.monotonic() - test_start
        if sample != last:
            log(f"t={elapsed:.3f}s {json.dumps(summarize(sample), ensure_ascii=False)}")
            last = sample
        if elapsed >= DURATION:
            break
        time.sleep(1)
    log(f"Итог под отключённой БД t={elapsed:.3f}s {json.dumps(summarize(sample), ensure_ascii=False)}")
    dump("get", "events", "--sort-by=.lastTimestamp")
    dump("get", "events", "--sort-by=.lastTimestamp", "-o", "custom-columns=FIRST:.firstTimestamp,LAST:.lastTimestamp,COUNT:.count,OBJECT:.involvedObject.name,REASON:.reason,MESSAGE:.message")
    dump("describe", "pods", "-l", "app=probe-demo")
    for name in sample[0]:
        if SCENARIO == "broken":
            dump("logs", name, "--previous", "--timestamps", "--tail=7", check=False)
        else:
            dump("exec", name, "--", "wget", "-q", "-S", "-T", "1", "-O", "-", "http://127.0.0.1:8080/")
    assert ready_count(sample, "db-service") == 0
    if SCENARIO == "broken":
        assert all(state["restarts"] > 0 for state in sample[0].values())
        assert all(
            state["pod_uid"] == initial[0][name]["pod_uid"] for name, state in sample[0].items()
        ) and set(sample[0]) == set(initial[0])
    else:
        assert sample[0].keys() == initial[0].keys()
        assert all(
            state["restarts"] == 0 and state["pod_uid"] == initial[0][name]["pod_uid"]
            for name, state in sample[0].items()
        )
        assert ready_count(sample, "web-app") == 0 and all(not s["ready"] for s in sample[0].values())
        failed_service = dump("exec", "pod/probe-client", "--", "wget", "-q", "-S", "-T", "2", "-O", "-", "http://web-app:8080/", check=False)
        assert failed_service.returncode != 0
        restore_start = time.monotonic()
        dump("scale", "deploy/db-service", "--replicas=1")
        last = None
        while time.monotonic() - restore_start < 90:
            recovered = snapshot()
            restore_elapsed = time.monotonic() - restore_start
            if recovered != last:
                log(f"restore_t={restore_elapsed:.3f}s {json.dumps(summarize(recovered), ensure_ascii=False)}")
                last = recovered
            if ready_count(recovered, "web-app") == 2 and ready_count(recovered, "db-service") == 1:
                break
            time.sleep(1)
        else:
            raise RuntimeError("Endpoints did not recover")
        assert recovered[0].keys() == initial[0].keys()
        assert all(
            v["pod_uid"] == initial[0][name]["pod_uid"] and v["restarts"] == 0
            for name, v in recovered[0].items()
        )
        dump("exec", "pod/probe-client", "--", "wget", "-q", "-S", "-T", "2", "-O", "-", "http://web-app:8080/")
        dump("get", "pods,svc,endpointslices", "-o", "wide")
except BaseException:
    run("scale", "deploy/db-service", "--replicas=1", check=False)
    raise
finally:
    stop_watch(watch)
    log("$ kubectl get pods -w -o wide")
    print(pod_watch.read_text().rstrip(), flush=True)
