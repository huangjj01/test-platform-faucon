"""本地开发时探测 Consul / Redis 是否在听，并在首次启动时写入默认 KV。

只在端口能连上且 /v1/status/leader 返回 200 时才认为 Consul 可用，
避免把一个碰巧占着 8500 端口的进程当成 Consul。
"""

import logging
import socket

import requests
from app.common.consul_sdk import consul_client
from app.config import settings

logger = logging.getLogger(__name__)

LOCAL_CONSUL_KV_SEEDS = {
    'config/pre-fix-admin/benchType': '["http","kafka","locust"]',
}


def is_port_open(host, port, timeout=1):
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def is_consul_available():
    host = getattr(settings, 'CONSUL_HOST', '127.0.0.1')
    port = getattr(settings, 'CONSUL_PORT', 8500)
    if not is_port_open(host, port):
        return False
    try:
        response = requests.get(f'http://{host}:{port}/v1/status/leader', timeout=2)
        return response.status_code == 200
    except requests.RequestException:
        return False


def is_redis_available():
    host = getattr(settings, 'REDIS_HOST', '127.0.0.1')
    port = getattr(settings, 'REDIS_PORT', 6379)
    return is_port_open(host, port)


def seed_local_consul_kv():
    if not is_consul_available():
        logger.info('Local consul unavailable, skip KV seed')
        return False

    client = consul_client()
    for key, value in LOCAL_CONSUL_KV_SEEDS.items():
        _, existing = client.kv.get(key)
        if existing is None:
            client.kv.put(key, value)
            logger.info('Seeded consul KV: %s', key)
    return True


def register_local_service(service_name, service_id, host, port):
    from utils.helper import register_service

    register_service(service_name, service_id, host, int(port), skip_health_check=True)
    logger.info(
        'Registered Consul service name=%s id=%s at %s:%s',
        service_name, service_id, host, port,
    )
