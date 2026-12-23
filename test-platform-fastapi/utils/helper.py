"""进程启动时用的 Consul 注册和 Redis 连接。

register_service 在非 force 且 standalone 模式下直接返回，不连 Consul。
redis_conn 把客户端赋给 app.common.redis_client.redis_connection，
RedisClient 和这里因此共享同一个连接。
"""

import logging
import socket

import consul
import redis
from app.common.consul_sdk import consul_client
from app.config import settings

from app.common import redis_client as redis_module

logger = logging.getLogger(__name__)


def register_service(service_name, service_id, address, service_port, skip_health_check=False, extra_tags=None, force=False):
    """向本机 Consul agent 注册服务。默认带 TCP 健康检查；压测 Agent 和本地开发传 skip_health_check。"""
    if not force and not getattr(settings, 'USE_CONSUL', False):
        logger.info('Skip consul register for %s (INFRA_MODE=standalone)', service_id)
        return
    client = consul_client()
    tags = ['version=1.0', 'urlprefix-/pfa', 'app=testing-platform']
    if extra_tags:
        tags.extend(extra_tags)
    kwargs = {
        'name': service_name,
        'service_id': service_id,
        'address': address,
        'port': service_port,
        'tags': tags,
    }
    if not skip_health_check:
        kwargs['check'] = consul.Check().tcp(address, service_port, '5s')
    client.agent.service.register(**kwargs)


def get_ip():
    hostname = socket.gethostname()
    return socket.gethostbyname(hostname)


def deregister_service(service_id, force=False):
    if not force and not getattr(settings, 'USE_CONSUL', False):
        return
    consul_client().agent.service.deregister(service_id)


def redis_conn():
    redis_module.redis_connection = redis.Redis(
        host=getattr(settings, 'REDIS_HOST', '127.0.0.1'),
        port=int(getattr(settings, 'REDIS_PORT', 6379)),
        decode_responses=True,
    )
    logger.info('Connected to redis at %s:%s', settings.REDIS_HOST, settings.REDIS_PORT)


def redis_disconn():
    client = redis_module.redis_connection
    if client is not None:
        try:
            client.connection_pool.disconnect()
        except Exception:
            logger.debug('Redis disconnect ignored', exc_info=True)
        redis_module.redis_connection = None
