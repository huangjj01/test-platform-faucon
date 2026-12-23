"""Publish signed Kafka configuration to the local Consul."""
import argparse
import base64
import hmac
import json
import secrets
import subprocess


def kubectl(*args, data=None):
    return subprocess.check_output(["kubectl", "--context", "docker-desktop", *args], input=data)


def get_key():
    raw = kubectl("-n", "test-platform", "get", "secret", "dma-kafka-routing",
                  "--ignore-not-found", "-o", "json")
    if raw:
        encoded = json.loads(raw)["data"]["signing-key"]
        return base64.b64decode(encoded)
    return secrets.token_hex(32).encode()


def publish(key, item, secret):
    payload = json.dumps(item, separators=(",", ":"))
    signature = hmac.digest(secret, (key + "\n" + payload).encode(), "sha256").hex()
    envelope = json.dumps({"payload": payload, "signature": signature})
    kubectl("-n", "tp-infra", "exec", "-i", "consul-0", "--", "consul",
            "kv", "put", key, "-", data=envelope.encode())
    print("Published", key)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("active", choices=("fixin", "dma"))
    parser.add_argument("--bootstrap", default="kafka.dma-test.svc:9092")
    for name in ("fixin", "dma"):
        parser.add_argument(f"--{name}-bootstrap")
        parser.add_argument(f"--{name}-request-topic")
        parser.add_argument(f"--{name}-report-topic")
    args = parser.parse_args()
    key = get_key()
    encoded = base64.b64encode(key).decode()
    for namespace in ("test-platform", "dma-test"):
        secret = {"apiVersion": "v1", "kind": "Secret",
                  "metadata": {"name": "dma-kafka-routing", "namespace": namespace},
                  "data": {"signing-key": encoded}}
        kubectl("apply", "--server-side", "-f", "-", data=json.dumps(secret).encode())
    for name, session in (("fixin", "FIXIN01"), ("dma", "DMA01")):
        publish(f"dma/kafka/routes/{name}",
                {"bootstrap": getattr(args, f"{name}_bootstrap") or args.bootstrap, "session": session,
                 "request_topic": getattr(args, f"{name}_request_topic") or name + ".order.request",
                 "report_topic": getattr(args, f"{name}_report_topic") or name + ".order.report"}, key)
    publish("dma/kafka/active", args.active, key)
