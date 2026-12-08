import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree
from xmlrpc.client import ServerProxy


def lxc(*args):
    return subprocess.check_output(['/snap/bin/lxc', *args], text=True).strip()


endpoint = 'http://127.0.0.1:2633/RPC2'
name = 'edge-lxd-node-01'
auth = Path('/var/lib/one/.one/one_auth').read_text().strip()
with ServerProxy(endpoint) as api:
    ok, payload, code = api.one.hostpool.info(auth)
if not ok:
    raise RuntimeError(f'OpenNebula one.hostpool.info failed with code {code}')

root = ElementTree.fromstring(payload)
host = next(node for node in root.findall('HOST') if node.findtext('NAME') == name)
share = {child.tag: int(child.text) for child in host.find('HOST_SHARE') if child.text and child.text.isdecimal()}
edge = next(item for item in json.loads(lxc('list', name, '--format=json')) if item['name'] == name)
cpu_weight = int(lxc('exec', name, '--', 'cat', '/sys/fs/cgroup/cpu.weight'))
memory_max = int(lxc('exec', name, '--', 'cat', '/sys/fs/cgroup/memory.max'))
edge_ipv4 = next(addr['address'] for addr in edge['state']['network']['eth0']['addresses'] if addr['family'] == 'inet')

assert host.findtext('STATE') == '2' and edge['status'] == 'Running'
report = {
    'HOST_POOL': {'HOST': [{
        'ID': int(host.findtext('ID')),
        'NAME': host.findtext('NAME'),
        'STATE': host.findtext('STATE'),
        'RUNNING_VMS': share['RUNNING_VMS'],
        'CLUSTER': host.findtext('CLUSTER'),
        'IM_MAD': host.findtext('IM_MAD'),
        'VM_MAD': host.findtext('VM_MAD'),
        'TEMPLATE': {
            'ARCH': host.findtext('TEMPLATE/ARCH'),
            'HOSTNAME': host.findtext('TEMPLATE/HOSTNAME'),
            'VERSION': host.findtext('TEMPLATE/VERSION'),
            'TOTAL_CPU': share['TOTAL_CPU'],
            'TOTAL_MEM': share['TOTAL_MEM'],
        },
        'HOST_SHARE': share,
    }]},
    'source': {'endpoint': endpoint, 'method': 'one.hostpool.info', 'collected_at_utc': datetime.now(timezone.utc).isoformat()},
    'edge_lxd': {
        'name': edge['name'], 'status': edge['status'], 'architecture': edge['architecture'],
        'ipv4': edge_ipv4, 'memory_max_bytes': memory_max, 'cpu_weight': cpu_weight,
        'source': 'lxc list --format=json and cgroup v2',
    },
}
print(json.dumps(report, indent=2))
