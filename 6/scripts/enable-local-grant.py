"""Enable the password grant for the test client on the loopback lab stack."""

import json
import os
from urllib.parse import urlencode
from urllib.request import Request, urlopen

base = "http://localhost:8080/auth"
form = urlencode({
    "grant_type": "password",
    "client_id": "admin-cli",
    "username": "admin",
    "password": os.environ["OR_ADMIN_PASSWORD"],
}).encode()
token_endpoint = f"{base}/realms/master/protocol/openid-connect/token"
with urlopen(Request(token_endpoint, data=form), timeout=10) as response:
    token = json.load(response)["access_token"]

headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
clients_endpoint = f"{base}/admin/realms/master/clients"
with urlopen(Request(f"{clients_endpoint}?clientId=openremote", headers=headers), timeout=10) as response:
    client, = json.load(response)

if not client["directAccessGrantsEnabled"]:
    client["directAccessGrantsEnabled"] = True
    update = Request(
        f"{clients_endpoint}/{client['id']}", data=json.dumps(client).encode(),
        headers=headers, method="PUT",
    )
    with urlopen(update, timeout=10):
        pass
print("Local OpenRemote client is ready for the lab run.")
