"""Consul KV 和健康实例查询。

KV 读取自动加前缀 ``config/pre-fix-admin/``，和历史 Java 服务共用同一片配置。
put/delete 不加前缀，调用方要自己传完整 key。

get_bench_types 在 standalone 或 Consul 失败时返回 http/kafka/locust，不让页面空着。
"""

import json
import logging

from app.common.consul_sdk import consul_client
from app.config import settings

logger = logging.getLogger(__name__)

DEFAULT_BENCH_TYPES = ['http', 'kafka', 'locust']


class ConsulClient:
    def __init__(self):
        self._conn = consul_client()

    def get(self, key):
        full_key = 'config/pre-fix-admin/' + key
        _, data = self._conn.kv.get(key=full_key)
        if not data or data.get('Value') is None:
            return None
        return data['Value'].decode('utf-8')

    def put(self, key, value):
        return self._conn.kv.put(key, value)

    def delete(self, key, recurse=False):
        return self._conn.kv.delete(key, recurse)

    def list_healthy_addresses(self, service_name, dc=None):
        from platform_config import service_endpoints

        datacenter = dc or service_endpoints.CONSUL_DC_CORE
        try:
            _, nodes = self._conn.health.service(service_name, passing=True, dc=datacenter)
        except Exception as exc:
            logger.warning('Consul health lookup failed for %s: %s', service_name, exc)
            return []
        hosts = []
        for node in nodes or []:
            service = node.get('Service') or {}
            address = service.get('Address') or (node.get('Node') or {}).get('Address')
            if address:
                hosts.append(address)
        return hosts


def get_bench_types():
    from app.config import settings

    if not getattr(settings, 'USE_CONSUL', False):
        return DEFAULT_BENCH_TYPES
    try:
        raw = ConsulClient().get('benchType')
        if not raw:
            return DEFAULT_BENCH_TYPES
        parsed = json.loads(raw) if isinstance(raw, str) else raw
        if isinstance(parsed, list) and parsed:
            return parsed
    except Exception as exc:
        logger.warning('Failed to read benchType from consul: %s', exc)
    return DEFAULT_BENCH_TYPES
