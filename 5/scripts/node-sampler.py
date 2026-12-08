import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

begin, seconds = float(sys.argv[1]), int(sys.argv[2])
fields = (
    "cpu.stat", "cpu.max", "cpuset.cpus.effective", "cpu.pressure",
    "memory.current", "memory.max", "memory.events", "memory.pressure", "memory.stat",
)
root = Path("/sys/fs/cgroup")
time.sleep(max(0, begin - time.time()))
start = time.monotonic()
while True:
    stamp = time.monotonic()
    values = {name: (root / name).read_text().strip() for name in fields}
    values["uptime"] = Path("/proc/uptime").read_text().strip()
    print(json.dumps({
        "utc": datetime.now(timezone.utc).isoformat(),
        "monotonic": stamp,
        "cgroup": values,
    }), flush=True)
    if stamp - start >= seconds:
        break
    time.sleep(2)
