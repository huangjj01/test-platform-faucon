"""压测 Agent 的主机列表，三处来源按顺序合并、去重：

1. 环境变量 BENCH_{HTTP,KAFKA,LOCUST}_HOSTS（逗号分隔），standalone 模式靠这个。
2. 库里 status=running 的 BenchmarkWorker，也就是本平台扩容出来的容器。
3. USE_CONSUL 时，再问 Consul 里对应服务的健康实例。

HTTP 作业式压测不走这个列表，视图直接返回 local-docker。
"""

import os

from app.config import settings

from platform_config import service_endpoints

HOST_ENV_BY_TYPE = {
    'http': 'BENCH_HTTP_HOSTS',
    'kafka': 'BENCH_KAFKA_HOSTS',
    'locust': 'BENCH_LOCUST_HOSTS',
}

SERVICE_BY_TYPE = {
    'http': 'BENCH_HTTP_SERVICE',
    'kafka': 'BENCH_KAFKA_SERVICE',
    'locust': 'BENCH_LOCUST_SERVICE',
}


def _unique(items):
    seen = set()
    result = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            result.append(item)
    return result


def _hosts_from_env(bench_type):
    raw = os.environ.get(HOST_ENV_BY_TYPE.get(bench_type, ''), '')
    return [item.strip() for item in raw.split(',') if item.strip()]


def _hosts_from_workers(bench_type):
    from sqlalchemy import select

    from app.models.native import BenchmarkWorker
    from app.native_db import SessionLocal

    with SessionLocal() as db:
        return list(db.scalars(
            select(BenchmarkWorker.host).where(
                BenchmarkWorker.bench_type == bench_type,
                BenchmarkWorker.status == 'running',
            )
        ).all())


def _hosts_from_consul(bench_type):
    from app.common.consul_client import ConsulClient

    service_name = getattr(service_endpoints, SERVICE_BY_TYPE[bench_type])
    return ConsulClient().list_healthy_addresses(service_name)


def list_benchmark_hosts(bench_type):
    hosts = _hosts_from_env(bench_type) + _hosts_from_workers(bench_type)
    if getattr(settings, 'USE_CONSUL', False) or getattr(settings, 'service_registry', '') == 'consul':
        hosts.extend(_hosts_from_consul(bench_type))
    return _unique(hosts)
