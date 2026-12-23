"""DMA execution environment saved with each submitted case."""
import json
import os
import redis
from .kafka_config import config_center, kafka_route, read_kv, ready_key


def route():
    defaults = json.loads(os.getenv("DMA_DEFAULT_TAGS", "{}"))
    if config_center() in ("consul", "nacos"):
        name = read_kv("dma/kafka/active")
        return dict(kafka_route(name), defaults=defaults)
    prefix = os.getenv("DMA_TOPIC_PREFIX", "dma")
    return {
        "session": os.getenv("FIX_SESSION_ID", "DMA01"),
        "prefix": prefix,
        "request_topic": prefix + ".order.request",
        "report_topic": prefix + ".order.report",
        "bootstrap": os.getenv("KAFKA_BOOTSTRAP"),
        "defaults": defaults,
    }


def require_ready(target):
    client = redis.Redis(host=os.environ["REDIS_HOST"],
                         port=int(os.getenv("REDIS_PORT", "6379")),
                         socket_timeout=2, socket_connect_timeout=2)
    key = ready_key(target) if config_center() in ("consul", "nacos") else (
        "{prefix}:{session}:consumer-ready".format(**target))
    if not client.exists(key):
        raise ValueError(f"{target['session']} 未登录或未启用订单消费")
