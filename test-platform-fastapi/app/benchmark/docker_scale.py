"""把 Kafka / Locust 的常驻 Agent 用 Docker 拉起来，并登记到 Consul。"""
import logging
import uuid

from sqlalchemy import select

from app.config import settings
from app.models.native import BenchmarkWorker
from app.native_db import SessionLocal
from platform_config import service_endpoints
from utils.helper import deregister_service, register_service
from utils.local_deps import is_consul_available

logger = logging.getLogger(__name__)

LABEL_ROLE = 'test-platform.role'
LABEL_TYPE = 'test-platform.bench_type'
LABEL_RUN = 'test-platform.run_id'

IMAGE_BY_TYPE = {
    'http': 'BENCH_HTTP_IMAGE',
    'kafka': 'BENCH_KAFKA_IMAGE',
    'locust': 'BENCH_LOCUST_IMAGE',
}

PORT_BY_TYPE = {
    'http': 'BENCH_HTTP_PORT',
    'kafka': 'BENCH_KAFKA_PORT',
    'locust': 'BENCH_LOCUST_PORT',
}

SERVICE_BY_TYPE = {
    'http': 'BENCH_HTTP_SERVICE',
    'kafka': 'BENCH_KAFKA_SERVICE',
    'locust': 'BENCH_LOCUST_SERVICE',
}


def _image_and_port(bench_type):
    image = getattr(service_endpoints, IMAGE_BY_TYPE[bench_type])
    port = getattr(service_endpoints, PORT_BY_TYPE[bench_type])
    return image, port


def _service_name(bench_type):
    return getattr(service_endpoints, SERVICE_BY_TYPE[bench_type])


def _docker_client():
    import docker
    return docker.from_env()


def scale(bench_type, replicas, run_id=None):
    if bench_type not in IMAGE_BY_TYPE:
        raise ValueError(f'Unsupported bench_type: {bench_type}')
    image, container_port = _image_and_port(bench_type)
    if not image:
        raise RuntimeError(f'Image for {bench_type} is not configured. Set {IMAGE_BY_TYPE[bench_type]}.')

    run_id = run_id or uuid.uuid4().hex
    client = _docker_client()
    created = []
    for index in range(int(replicas)):
        name = f'bench-{bench_type}-{run_id[:8]}-{index}'
        kwargs = {
            'image': image,
            'detach': True,
            'name': name,
            'labels': {
                LABEL_ROLE: 'bench',
                LABEL_TYPE: bench_type,
                LABEL_RUN: run_id,
            },
            'ports': {f'{container_port}/tcp': None},
        }
        if service_endpoints.BENCH_DOCKER_NETWORK:
            kwargs['network'] = service_endpoints.BENCH_DOCKER_NETWORK
        container = client.containers.run(**kwargs)
        container.reload()
        host_port = _published_port(container, container_port)
        host = service_endpoints.BENCH_DOCKER_HOST_IP
        with SessionLocal.begin() as db:
            worker = BenchmarkWorker(
                run_id=run_id,
                bench_type=bench_type,
                container_id=container.id,
                container_name=name,
                host=host,
                port=host_port or container_port,
                status='running',
            )
            db.add(worker)
            db.flush()
            db.refresh(worker)
            snapshot = worker
        _register_worker(bench_type, snapshot)
        created.append(snapshot)
        logger.info('Started bench worker %s (%s:%s)', name, host, snapshot.port)
    return run_id, created


def cleanup(run_id=None, bench_type=None, orphan=False):
    client = None
    try:
        client = _docker_client()
    except Exception as exc:
        logger.warning('Docker client unavailable during cleanup: %s', exc)

    removed = 0
    with SessionLocal.begin() as db:
        query = select(BenchmarkWorker).where(BenchmarkWorker.status == 'running')
        if run_id:
            query = query.where(BenchmarkWorker.run_id == run_id)
        if bench_type:
            query = query.where(BenchmarkWorker.bench_type == bench_type)
        workers = list(db.scalars(query).all())
        for worker in workers:
            _deregister_worker(worker)
            if client is not None:
                _remove_container(client, worker.container_id)
            worker.status = 'stopped'
            removed += 1

    if orphan and client is not None:
        removed += _cleanup_orphans(client, run_id, bench_type)
    return removed


def _published_port(container, container_port):
    ports = (container.attrs.get('NetworkSettings') or {}).get('Ports') or {}
    bindings = ports.get(f'{container_port}/tcp') or []
    if bindings:
        return int(bindings[0].get('HostPort') or container_port)
    return container_port


def _register_worker(bench_type, worker):
    if not settings.USE_CONSUL or not is_consul_available():
        return
    try:
        register_service(
            _service_name(bench_type),
            f'bench-{worker.container_id[:12]}',
            worker.host,
            worker.port,
            skip_health_check=True,
            extra_tags=[f'run_id={worker.run_id}', f'bench_type={bench_type}'],
        )
    except Exception as exc:
        logger.warning('Failed to register worker in consul: %s', exc)


def _deregister_worker(worker):
    if not settings.USE_CONSUL:
        return
    try:
        deregister_service(f'bench-{worker.container_id[:12]}')
    except Exception as exc:
        logger.debug('Consul deregister skipped: %s', exc)


def _remove_container(client, container_id):
    try:
        container = client.containers.get(container_id)
        container.remove(force=True)
    except Exception as exc:
        logger.warning('Failed to remove container %s: %s', container_id, exc)


def _cleanup_orphans(client, run_id, bench_type):
    filters = {'label': f'{LABEL_ROLE}=bench'}
    removed = 0
    for container in client.containers.list(all=True, filters=filters):
        labels = container.labels or {}
        if run_id and labels.get(LABEL_RUN) != run_id:
            continue
        if bench_type and labels.get(LABEL_TYPE) != bench_type:
            continue
        with SessionLocal() as db:
            tracked = db.scalar(
                select(BenchmarkWorker.id).where(
                    BenchmarkWorker.container_id == container.id,
                    BenchmarkWorker.status == 'running',
                )
            )
        if tracked:
            continue
        try:
            container.remove(force=True)
            removed += 1
        except Exception as exc:
            logger.warning('Failed to remove orphan container %s: %s', container.id, exc)
    return removed
