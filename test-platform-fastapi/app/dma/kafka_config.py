"""Read a signed Kafka route from Consul or Nacos."""
import hashlib
import hmac
import json
import os
from urllib.parse import quote
from urllib.request import Request, urlopen

NACOS_CONFIG = {
    "dma/kafka/active": "dma.kafka.active",
    "dma/kafka/routes/fixin": "dma.kafka.route.fixin.json",
    "dma/kafka/routes/dma": "dma.kafka.route.dma.json",
}


def config_center():
    mode = (os.getenv("CONFIG_CENTER") or "").strip().lower()
    if mode in ("consul", "nacos", "none"):
        return mode
    if os.getenv("DMA_CONSUL_ROUTE") == "1" or os.getenv("FIX_CONSUL_ROUTE") == "1":
        return "consul"
    return "none"


def _verify(key, envelope):
    if not isinstance(envelope, dict):
        raise ValueError("Kafka route is unsigned")
    payload, signature = envelope.get("payload"), envelope.get("signature")
    if not isinstance(payload, str) or not isinstance(signature, str):
        raise ValueError("Kafka route is unsigned")
    secret = os.environ["DMA_ROUTE_SIGNING_KEY"].encode()
    message = (key + "\n" + payload).encode()
    if not hmac.compare_digest(hmac.digest(secret, message, "sha256").hex(), signature):
        raise ValueError("Kafka route signature is invalid")
    return json.loads(payload)


def _read_consul(key):
    address = os.environ["CONSUL_HTTP_ADDR"].rstrip("/")
    headers = {}
    if os.getenv("CONSUL_HTTP_TOKEN"):
        headers["X-Consul-Token"] = os.environ["CONSUL_HTTP_TOKEN"]
    request = Request(f"{address}/v1/kv/{quote(key)}?raw", headers=headers)
    with urlopen(request, timeout=3) as response:
        return json.load(response)


def _read_nacos(key):
    from app.common.nacos_sdk import NacosClient

    data_id = NACOS_CONFIG.get(key)
    if not data_id:
        raise ValueError(f"未知配置 {key}")
    return json.loads(NacosClient().get_config(data_id))


def read_kv(key):
    mode = config_center()
    if mode == "nacos":
        envelope = _read_nacos(key)
    elif mode == "consul":
        envelope = _read_consul(key)
    else:
        raise ValueError("CONFIG_CENTER 未启用")
    return _verify(key, envelope)


def kafka_route(name):
    if name not in ("fixin", "dma"):
        raise ValueError(f"未知 DMA 执行路由 {name!r}")
    values = read_kv(f"dma/kafka/routes/{name}")
    required = ("bootstrap", "session", "request_topic", "report_topic")
    if not isinstance(values, dict) or any(
            not isinstance(values.get(field), str) or not values[field].strip()
            for field in required):
        raise ValueError(f"Kafka 路由 {name} 配置不完整")
    return {**{field: values[field] for field in required}, "prefix": name}


def ready_key(config):
    fields = ("bootstrap", "request_topic", "report_topic")
    address = json.dumps([config[field] for field in fields], separators=(",", ":"))
    digest = hashlib.sha256(address.encode()).hexdigest()[:20]
    return "{prefix}:{session}:consumer-ready:".format(**config) + digest
