"""HTTP 压测执行，支持本地 Docker 和集群 Kubernetes Job。"""
import logging
import os
import threading
import time
import uuid
from datetime import datetime

from sqlalchemy import select

from app.common.httpx_client import request as http_request

from app.auto_api.json_util import dumps_json
from app.benchmark import docker_scale
from app.benchmark.engines.wrk2 import build_command, build_job_env, duration_seconds, parse_wrk2_output
from app.benchmark.history import finish_execution, start_execution
from app.benchmark.kubernetes_jobs import KubernetesJobClient, job_name, normalize_job_resources
from app.config import settings
from app.models.native import BenchmarkTesting, BenchmarkWorker
from app.native_db import SessionLocal
from app.native_redis import redis_connection
from platform_config import service_endpoints

logger = logging.getLogger(__name__)

LABEL_CASE = 'test-platform.case_name'
DEFAULT_IMAGE = 'test-platform/bench-http:local'
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _docker_client():
    import docker
    return docker.from_env()


def _image():
    return service_endpoints.BENCH_HTTP_IMAGE or DEFAULT_IMAGE


def _timeout_pad():
    try:
        return int(getattr(service_endpoints, 'BENCH_JOB_TIMEOUT_PAD', 30) or 30)
    except (TypeError, ValueError):
        return 30


def _resource_kwargs():
    kwargs = {}
    mem = getattr(service_endpoints, 'BENCH_JOB_MEM_LIMIT', '') or '512m'
    if mem:
        kwargs['mem_limit'] = mem
    try:
        cpus = float(getattr(service_endpoints, 'BENCH_JOB_CPUS', 2) or 2)
    except (TypeError, ValueError):
        cpus = 2.0
    if cpus > 0:
        kwargs['nano_cpus'] = int(cpus * 1e9)
    return kwargs


def _image_context():
    # wrk2 源码位于 bench/vendor，构建上下文必须是 bench。
    return os.path.join(BASE_DIR, 'bench')


def _executor_mode():
    mode = str(getattr(service_endpoints, 'BENCH_EXECUTOR', 'auto') or 'auto').lower()
    if mode == 'auto':
        return 'kubernetes' if settings.run_env == 'k8s' else 'docker'
    if mode in ('kubernetes', 'docker', 'local'):
        return mode
    raise RuntimeError('BENCH_EXECUTOR must be auto, kubernetes, docker, or local')


def _docker_available():
    try:
        client = _docker_client()
        client.ping()
        return True
    except Exception:
        return False


def start_http_job(name, testing_detail):
    env = build_job_env(testing_detail)
    run_id = uuid.uuid4().hex
    start_execution(name, run_id, 'http')
    timeout = duration_seconds(env['DURATION']) + _timeout_pad()
    _set_case_running(name, run_id, timeout + 900)
    mode = _executor_mode()
    if mode == 'kubernetes':
        target = _run_kubernetes_job
        resources = normalize_job_resources(testing_detail)
        args = (name, run_id, timeout, env, resources)
    elif mode == 'docker' and _docker_available():
        target = _run_and_collect
        args = (name, run_id, timeout, env)
    elif mode == 'local' or settings.run_env == 'local' or settings.infra_mode == 'standalone':
        target = _run_local_http
        args = (name, run_id, testing_detail)
    else:
        _finish_job(name, run_id, env, '', -1, 'Docker is not available')
        raise RuntimeError('Docker is not available')
    threading.Thread(target=target, args=args, daemon=True).start()
    return run_id


def _run_local_http(name, run_id, testing_detail):
    url = (testing_detail.get('urls') or testing_detail.get('target') or '').strip()
    method = (testing_detail.get('http_type') or 'GET').upper()
    duration = duration_seconds(testing_detail.get('duration') or '1s')
    started = time.time()
    ok = 0
    failed = 0
    last_error = ''
    while time.time() - started < max(duration, 1):
        case = _get_case(name)
        if case is None or case.status == 'stopped':
            return
        try:
            response = http_request(method, url, headers={'X-Test-Platform-Source': 'benchmark'}, timeout=5)
            if response.status_code < 500:
                ok += 1
            else:
                failed += 1
        except Exception as exc:
            failed += 1
            last_error = str(exc)
        time.sleep(0.05)
    status = 'finished' if failed == 0 and ok > 0 else 'failed'
    payload = {
        'engine': 'local-http',
        'status': status,
        'ok': ok,
        'failed': failed,
        'url': url,
        'finished_at': datetime.utcnow().isoformat(),
    }
    if last_error:
        payload['error'] = last_error
    _write_case(name, status=status, result=payload)
    finish_execution(run_id, status, payload)
    _clear_lock(name)


def _container_kwargs(name, run_id, env):
    kwargs = {
        'image': _image(),
        'detach': True,
        'name': 'bench-http-%s' % run_id[:8],
        'environment': env,
        'labels': {
            docker_scale.LABEL_ROLE: 'bench',
            docker_scale.LABEL_TYPE: 'http',
            docker_scale.LABEL_RUN: run_id,
            LABEL_CASE: name,
        },
    }
    kwargs.update(_resource_kwargs())
    if service_endpoints.BENCH_DOCKER_NETWORK:
        kwargs['network'] = service_endpoints.BENCH_DOCKER_NETWORK
    return kwargs


def _ensure_image(client, image):
    try:
        client.images.get(image)
        return
    except Exception:
        context = _image_context()
        dockerfile = os.path.join(context, 'http', 'Dockerfile')
        if not os.path.isfile(dockerfile):
            raise RuntimeError('HTTP bench Dockerfile not found at %s' % dockerfile)
        client.images.build(path=context, dockerfile='http/Dockerfile', tag=image, rm=True)


def _run_kubernetes_job(name, run_id, timeout, env, resources):
    """Create one wrk2 Job and collect its Pod output."""
    client = None
    try:
        client = KubernetesJobClient()
        client.create(run_id, _image(), env, timeout, resources=resources)
        with SessionLocal.begin() as db:
            db.add(BenchmarkWorker(
                run_id=run_id,
                bench_type='http',
                container_id='k8s-job:%s' % job_name(run_id),
                container_name=job_name(run_id),
                host='kubernetes',
                port=0,
                status='running',
            ))
        raw, exit_code, parse_error = client.wait(run_id, timeout)
        _finish_job(name, run_id, env, raw, exit_code, parse_error, backend='kubernetes')
    except Exception as exc:
        logger.exception('Kubernetes HTTP bench Job failed for %s', name)
        _finish_job(name, run_id, env, '', -1, str(exc), backend='kubernetes')
    finally:
        if client is not None:
            try:
                client.delete(run_id)
            except Exception:
                logger.debug('Kubernetes Job cleanup skipped for %s', run_id, exc_info=True)


def _run_and_collect(name, run_id, timeout, env):
    try:
        client = _docker_client()
        _ensure_image(client, _image())
        kwargs = _container_kwargs(name, run_id, env)
        container = client.containers.run(**kwargs)
        with SessionLocal.begin() as db:
            db.add(BenchmarkWorker(
                run_id=run_id,
                bench_type='http',
                container_id=container.id,
                container_name=kwargs['name'],
                host='local-docker',
                port=0,
                status='running',
            ))
        _wait_and_collect(name, run_id, container.id, timeout, env)
    except Exception as exc:
        logger.exception('HTTP bench job failed for %s', name)
        _finish_job(name, run_id, env, '', -1, str(exc))


def stop_http_job(name, testing_detail=None):
    testing = testing_detail or {}
    run_id = testing.get('run_id')
    case = _get_case(name)
    if not run_id and case is not None:
        run_id = case.run_id
    payload = {
        'engine': 'wrk2',
        'status': 'stopped',
        'message': 'cancelled',
        'finished_at': datetime.utcnow().isoformat(),
    }
    _write_case(name, status='stopped', result=payload)
    finish_execution(run_id, 'stopped', payload)
    _clear_lock(name)
    if run_id:
        is_kubernetes = _kill_workers(run_id)
        if is_kubernetes:
            _mark_workers_stopped(run_id)
        else:
            docker_scale.cleanup(run_id=run_id)
    return True


def _wait_and_collect(name, run_id, container_id, timeout, env):
    raw = ''
    exit_code = -1
    parse_error = ''
    try:
        client = _docker_client()
        container = client.containers.get(container_id)
        try:
            waited = container.wait(timeout=timeout)
            exit_code = waited.get('StatusCode', 1) if isinstance(waited, dict) else 1
        except Exception as exc:
            parse_error = 'wait timeout or docker error: %s' % exc
            try:
                container.kill()
            except Exception:
                logger.debug('kill after wait failure skipped', exc_info=True)
        try:
            container.reload()
            raw = container.logs(stdout=True, stderr=True).decode('utf-8', errors='replace')
        except Exception as exc:
            parse_error = (parse_error + '; ' if parse_error else '') + 'failed to read logs: %s' % exc
    except Exception as exc:
        parse_error = 'container missing: %s' % exc
    finally:
        _finish_job(name, run_id, env, raw, exit_code, parse_error)


def _finish_job(name, run_id, env, raw, exit_code, parse_error, backend='docker'):
    case = _get_case(name)
    if case is None:
        _cleanup_workers(run_id, backend)
        _clear_lock(name)
        return
    if case.status == 'stopped':
        _cleanup_workers(run_id, backend)
        _clear_lock(name)
        return
    metrics, parsed = parse_wrk2_output(raw)
    status = 'finished' if exit_code == 0 and parsed else 'failed'
    if status == 'failed' and not parse_error and not parsed:
        parse_error = 'unable to parse wrk2 output'
    payload = {
        'engine': 'wrk2',
        'status': status,
        'exit_code': exit_code,
        'command': build_command(env),
        'finished_at': datetime.utcnow().isoformat(),
        'raw': raw,
        'metrics': metrics,
    }
    if parse_error:
        payload['parse_error'] = parse_error
    _write_case(name, status=status, result=payload)
    finish_execution(run_id, status, payload)
    _cleanup_workers(run_id, backend)
    _clear_lock(name)


def recover_running_jobs():
    with SessionLocal.begin() as db:
        rows = db.scalars(select(BenchmarkTesting).where(BenchmarkTesting.status.in_(['running', 'queued', 'stopping']))).all()
        for row in rows:
            row.status = 'failed'
            row.result = dumps_json({
                'status': 'failed',
                'message': 'recovered after process restart',
                'finished_at': datetime.utcnow().isoformat(),
            })
            row.updated_time = datetime.utcnow()


def _get_case(name):
    with SessionLocal() as db:
        return db.scalar(select(BenchmarkTesting).where(BenchmarkTesting.name == name))


def _set_case_running(name, run_id, ttl):
    with SessionLocal.begin() as db:
        obj = db.scalar(select(BenchmarkTesting).where(BenchmarkTesting.name == name))
        if obj is None:
            raise RuntimeError('case not found')
        obj.status = 'running'
        obj.run_id = run_id
        obj.result = dumps_json({'engine': 'wrk2', 'status': 'running', 'message': 'preparing'})
        obj.updated_time = datetime.utcnow()
    try:
        redis_connection.set(name, '1', ex=ttl)
    except Exception:
        logger.debug('redis lock skipped for %s', name)


def _write_case(name, status, result):
    with SessionLocal.begin() as db:
        obj = db.scalar(select(BenchmarkTesting).where(BenchmarkTesting.name == name))
        if obj is None:
            return
        obj.status = status
        obj.result = dumps_json(result) if not isinstance(result, str) else result
        obj.updated_time = datetime.utcnow()


def _clear_lock(name):
    try:
        redis_connection.delete(name)
    except Exception:
        logger.debug('redis unlock skipped for %s', name)


def _kill_workers(run_id):
    with SessionLocal() as db:
        workers = db.scalars(
            select(BenchmarkWorker).where(BenchmarkWorker.run_id == run_id, BenchmarkWorker.status == 'running')
        ).all()
        ids = [worker.container_id for worker in workers if not worker.container_id.startswith('k8s-job:')]
        has_kubernetes_job = any(worker.container_id.startswith('k8s-job:') for worker in workers)
    if has_kubernetes_job:
        _delete_kubernetes_job(run_id)
    if not ids:
        return has_kubernetes_job
    try:
        client = _docker_client()
    except Exception:
        return
    for container_id in ids:
        try:
            client.containers.get(container_id).kill()
        except Exception:
            logger.debug('kill %s skipped', container_id, exc_info=True)
    return has_kubernetes_job


def _mark_workers_stopped(run_id):
    with SessionLocal.begin() as db:
        workers = db.scalars(
            select(BenchmarkWorker).where(
                BenchmarkWorker.run_id == run_id,
                BenchmarkWorker.status == 'running',
            )
        ).all()
        for worker in workers:
            worker.status = 'stopped'


def _cleanup_workers(run_id, backend):
    if backend == 'kubernetes':
        _mark_workers_stopped(run_id)
    else:
        docker_scale.cleanup(run_id=run_id)


def _delete_kubernetes_job(run_id):
    try:
        KubernetesJobClient().delete(run_id)
    except Exception:
        # Local Docker runs do not have a Kubernetes client or cluster.
        logger.debug('Kubernetes Job deletion skipped for %s', run_id, exc_info=True)
