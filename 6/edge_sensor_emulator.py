#!/usr/bin/env python3
"""Exercise the local Variant C path through Mosquitto and OpenRemote."""

import argparse
import json
import os
import subprocess
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

STUDENT_ID = 409659
THRESHOLD_TENTHS = 700 + STUDENT_ID % 151
READINGS_TENTHS = (712, 846, 847, 848, 915, 732)
REALM = "master"
TOPIC = f"otv/{STUDENT_ID}/grid"


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def classify(sample):
    return sample > THRESHOLD_TENTHS


def event_payload(sample, sequence, run_id):
    critical = classify(sample)
    return {
        "id": f"{run_id}-{sequence}",
        "sequence": sequence,
        "captured_at": utc(),
        "voltage": sample / 10,
        "threshold": THRESHOLD_TENTHS / 10,
        "status": "CRITICAL" if critical else "NORMAL",
        "priority": "highest" if critical else "normal",
    }


class Api:
    def __init__(self, base, secret):
        self.base = base.rstrip("/")
        self.token = None
        grant = urlencode({
            "grant_type": "password",
            "client_id": os.environ.get("OR_CLIENT_ID", "openremote"),
            "username": "admin",
            "password": secret,
        }).encode()
        _, reply = self.call(
            "POST", f"/auth/realms/{REALM}/protocol/openid-connect/token",
            grant, content_type="application/x-www-form-urlencoded",
        )
        self.token = reply["access_token"]

    def call(self, method, path, data=None, content_type="application/json"):
        headers = {"Accept": "application/json"}
        if data is not None:
            headers["Content-Type"] = content_type
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if data is not None and content_type == "application/json":
            data = json.dumps(data).encode()
        try:
            with urlopen(Request(self.base + path, data=data, headers=headers, method=method), timeout=10) as reply:
                value = reply.read()
                return reply.status, json.loads(value) if value else None
        except HTTPError as error:
            detail = error.read().decode(errors="replace")[:350] if "/token" not in path else ""
            raise RuntimeError(f"{method} {path} returned HTTP {error.code} {detail}".strip()) from error

    def resource(self, method, path, data=None):
        return self.call(method, f"/api/{REALM}{path}", data)

    def await_attribute(self, asset, name, expected):
        until = time.monotonic() + 12
        while time.monotonic() < until:
            _, reply = self.resource("GET", f"/asset/{asset}")
            attribute = reply["attributes"][name]
            if attribute.get("value") == expected:
                assert attribute.get("timestamp"), attribute
                return attribute
            time.sleep(0.12)
        raise RuntimeError(f"OpenRemote did not persist {name}={expected!r}")


def make_rule(asset_id):
    return """import org.openremote.model.query.AssetQuery
import org.openremote.model.attribute.AttributeEvent

String assetId = %s
def engine = binding.rules
def assets = binding.assets
String dedupKey = "lastCritical_" + assetId

engine.add()
  .name("Acknowledge critical voltage event")
  .when({ facts ->
    def state = facts.matchAssetState(new AssetQuery().ids(assetId).attributeName("alertStatus"))
      .findFirst().orElse(null)
    def value = state == null ? null : state.value
    if (value instanceof Optional) value = value.orElse(null)
    if (!(value instanceof String) || !value.startsWith("CRITICAL|")) return false
    if (facts.matchFirst(dedupKey).orElse("") == value) return false
    facts.bind("currentAlert", value)
    return true
  })
  .then({ facts ->
    String alert = facts.bound("currentAlert")
    facts.put(dedupKey, alert)
    assets.dispatch(new AttributeEvent(assetId, "ruleAck", alert, System.currentTimeMillis()))
  })
""" % json.dumps(asset_id)


def publish(payload, suffix, qos):
    subprocess.run([
        "mosquitto_pub", "-h", "127.0.0.1", "-p", "1883",
        "-q", str(qos), "-t", f"{TOPIC}/{suffix}", "-m", json.dumps(payload),
    ], check=True, timeout=8)


def publish_alerts(alerts):
    started = time.monotonic()
    result = subprocess.run([
        "mosquitto_pub", "-h", "127.0.0.1", "-p", "1883",
        "-q", "1", "-t", f"{TOPIC}/alert", "-l", "-d",
    ], input="".join(json.dumps(item) + "\n" for item in alerts),
        text=True, capture_output=True, check=True, timeout=8)
    confirmations = [line for line in result.stdout.splitlines() if "received PUBACK" in line]
    if len(confirmations) != len(alerts) or any("RC:0" not in line for line in confirmations):
        raise RuntimeError(f"Expected {len(alerts)} successful MQTT PUBACK responses, got {confirmations!r}")
    return (time.monotonic() - started) * 1000


def test_pipeline(output, base, secret):
    run_id = uuid.uuid4().hex[:10]
    expected_alerts = sum(classify(sample) for sample in READINGS_TENTHS)
    api = Api(base, secret)
    create_code, asset = api.resource("POST", "/asset", {
        "name": "Edge Grid 409659 " + run_id,
        "type": "ThingAsset",
        "realm": REALM,
        "attributes": {
            "location": {"name": "location", "type": "GEO_JSONPoint"},
            "notes": {"name": "notes", "type": "text", "value": "Simulated electrical grid telemetry"},
            "voltage": {"name": "voltage", "type": "number", "value": 0, "meta": {"storeDataPoints": True}},
            "alertStatus": {"name": "alertStatus", "type": "text", "value": "NORMAL", "meta": {"ruleState": True}},
            "ruleAck": {"name": "ruleAck", "type": "text", "value": ""},
        },
    })
    asset_id = asset["id"]
    rule = make_rule(asset_id)
    rule_code, rule_id = api.resource("POST", "/rules/realm", {
        "type": "realm", "realm": REALM, "name": "Edge 409659 threshold " + run_id,
        "lang": "GROOVY", "rules": rule, "enabled": True,
    })
    _, stored_rule = api.resource("GET", f"/rules/realm/{rule_id}")
    assert stored_rule["enabled"] and stored_rule["name"].endswith(run_id)
    (output / "threshold_rule.groovy").write_text(rule)
    subscriber = subprocess.Popen([
        "mosquitto_sub", "-h", "127.0.0.1", "-p", "1883",
        "-q", "1", "-t", f"{TOPIC}/#", "-C", str(len(READINGS_TENTHS) + expected_alerts),
        "-W", "50", "-F", "%t %q %p",
    ], text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    receipt = []
    try:
        time.sleep(0.35)
        print(f"{utc()} START edge_run={run_id} threshold={THRESHOLD_TENTHS / 10:.1f} asset={asset_id} rule={rule_id}")
        pending = [event_payload(sample, index, run_id) for index, sample in enumerate(READINGS_TENTHS, 1)]
        alerts = [item for item in pending if item["status"] == "CRITICAL"]
        for item in alerts:
            print(
                f"{utc()} [THRESHOLD_VIOLATION] voltage={item['voltage']:.1f} "
                f"threshold={item['threshold']:.1f} id={item['id']} priority=highest "
                f"pending_normal={len(pending)}"
            )
        mqtt_ms = publish_alerts(alerts)
        print(f"{utc()} [MQTT_PUBACK] alerts={len(alerts)} qos=1 batch_elapsed_ms={mqtt_ms:.2f}")

        for item in alerts:
            started = time.monotonic()
            marker = f"CRITICAL|{item['id']}|{item['voltage']:.1f}"
            code, _ = api.resource("PUT", f"/asset/{asset_id}/attribute/alertStatus", marker)
            persist = api.await_attribute(asset_id, "alertStatus", marker)
            ack = api.await_attribute(asset_id, "ruleAck", marker)
            elapsed = (time.monotonic() - started) * 1000
            print(f"{utc()} [RULE_ACK] id={item['id']} http={code} rule_readback_ms={elapsed:.2f}")
            receipt.append({
                "kind": "alert", "event": item, "http_status": code,
                "stored": persist, "rule_ack": ack,
                "observed_rule_ack_ms": round(elapsed, 2),
            })

        for item in pending:
            publish(item, "telemetry", 0)
            code, _ = api.resource("PUT", f"/asset/{asset_id}/attribute/voltage", item["voltage"])
            stored = api.await_attribute(asset_id, "voltage", item["voltage"])
            print(f"{utc()} [TELEMETRY] id={item['id']} voltage={item['voltage']:.1f} status={item['status']} http={code} readback={stored['value']}")
            receipt.append({"kind": "telemetry", "event": item, "http_status": code, "stored": stored})

        messages, error = subscriber.communicate(timeout=10)
        if subscriber.returncode:
            raise RuntimeError(f"MQTT subscriber returned {subscriber.returncode}: {error}")
        received = []
        for line in messages.splitlines():
            topic, qos, body = line.split(" ", 2)
            received.append({"topic": topic, "qos": int(qos), "payload": json.loads(body)})
            print(f"{utc()} [MQTT_RECEIPT] {line}")
        want = [(f"{TOPIC}/alert", 1, item["id"]) for item in alerts]
        want += [(f"{TOPIC}/telemetry", 0, item["id"]) for item in pending]
        assert [(m["topic"], m["qos"], m["payload"]["id"]) for m in received] == want
        _, final_asset = api.resource("GET", f"/asset/{asset_id}")
        assert final_asset["attributes"]["voltage"]["value"] == pending[-1]["voltage"]
        assert final_asset["attributes"]["ruleAck"]["value"] == receipt[len(alerts) - 1]["rule_ack"]["value"]
        report = {
            "student_id": STUDENT_ID, "variant": "C — Energy Grid & Threshold Alerting",
            "run_id": run_id, "threshold": THRESHOLD_TENTHS / 10, "platform": "OpenRemote",
            "asset": {"id": asset_id, "creation_http_status": create_code, "name": asset["name"], "realm": REALM},
            "rule": {"id": rule_id, "name": stored_rule["name"], "enabled": True, "creation_http_status": rule_code},
            "telemetry_received": len(pending), "critical_alerts_received": len(alerts),
            "rule_acknowledgements": len(alerts), "openremote_readbacks": receipt,
            "mqtt_alert_batch_puback_ms": round(mqtt_ms, 2),
            "broker_received": received, "final_attributes": final_asset["attributes"],
        }
        (output / "openremote_ingest_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        print(f"{utc()} END edge_run={run_id} telemetry={len(pending)} alerts={len(alerts)} rule_ack={len(alerts)}")
    finally:
        if subscriber.poll() is None:
            subscriber.terminate()
            subscriber.wait(timeout=5)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("."))
    parser.add_argument("--base", default="http://localhost:8080")
    parser.add_argument("--self-test", action="store_true")
    options = parser.parse_args()
    if options.self_test:
        assert THRESHOLD_TENTHS == 847
        assert [classify(n) for n in READINGS_TENTHS] == [False, False, False, True, True, False]
        assert "CRITICAL|" in make_rule("testAsset")
        print("Threshold 84.7: below and equal are normal, above is critical.")
        return
    options.output.mkdir(parents=True, exist_ok=True)
    test_pipeline(options.output, options.base, os.environ["OR_ADMIN_PASSWORD"])


if __name__ == "__main__":
    main()
