"""一次 UI 执行起一个 Playwright 容器，跑完读 result.json，再删掉容器。

请求线程只负责落 run、写 case.json 并返回 run_id。Docker 在 daemon 线程里。
用户停止之后，收尾不再改结论。
"""

import logging
import os
import shutil
import threading
from datetime import timedelta

from django.conf import settings
from django.db import close_old_connections
from django.utils import timezone

from app.auto_api.json_util import dumps_json, parse_maybe_json
from app.ui_auto.compile import compile_case
from app.ui_auto.paths import abs_under_root, ensure_dir, run_relative, ui_root, write_private
from app.models import UiRun
from platform_config import service_endpoints

logger = logging.getLogger(__name__)

LABEL_ROLE = 'test-platform.role'
LABEL_RUN = 'test-platform.run'
LABEL_CASE = 'test-platform.case_id'
_STARTING_GRACE_SECONDS = 15


class CaseBusy(Exception):
    pass


class JobLimitReached(Exception):
    pass


def start_case(case, created_by=''):
    """编译用例、写入运行目录并启动作业线程。返回 run id。"""
    purge_expired_artifacts()
    _recover_lost_run(case)
    limit = int(service_endpoints.UI_MAX_CONCURRENT or 2)
    if UiRun.objects.filter(status='running').count() >= limit:
        raise JobLimitReached()
    payload = compile_case(case)
    run = UiRun.objects.create(
        team_id=case.team_id,
        case=case,
        case_name=case.name,
        group='',
        trigger='single',
        status='running',
        created_by=created_by or '',
    )
    run.artifact_dir = run_relative(run.id)
    run.container_name = 'ui-pw-%s' % run.id
    run.save(update_fields=['artifact_dir', 'container_name'])
    case.status = 'running'
    case.last_run = run
    case.save(update_fields=['status', 'last_run'])
    host_dir = abs_under_root(run.artifact_dir)
    try:
        ensure_dir(host_dir)
        _write_case_file(host_dir, case, payload, run.id)
    except Exception:
        _mark_env_failed(run, case, 'failed to write case.json')
        raise
    timeout = int(payload.get('case_timeout_s') or 180) + 30
    thread = threading.Thread(
        target=_run_and_collect,
        args=(run.id, host_dir, timeout),
        daemon=True,
        name=run.container_name,
    )
    thread.start()
    return run.id


def stop_run(run):
    """把仍在跑的记录标成 stopped，并尽量杀掉容器。已经终态则不动结论。"""
    if run.status in ('finished', 'failed', 'stopped'):
        return run
    run.status = 'stopped'
    run.finished_at = timezone.now()
    run.save(update_fields=['status', 'finished_at'])
    if run.case_id:
        case = run.case
        case.status = 'stopped'
        case.save(update_fields=['status'])
    _kill_container(run)
    return run


def purge_expired_artifacts():
    days = int(service_endpoints.UI_ARTIFACT_TTL_DAYS or 7)
    cutoff = timezone.now() - timedelta(days=days)
    rows = UiRun.objects.exclude(status='running').filter(finished_at__lt=cutoff)
    for row in rows:
        path = abs_under_root(row.artifact_dir)
        if path and os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)


def _recover_lost_run(case):
    if case.status != 'running' or not case.last_run_id:
        return
    run = case.last_run
    if run is None or run.status != 'running':
        case.status = (run.conclusion if run else '') or 'env_failed'
        case.save(update_fields=['status'])
        return
    age = (timezone.now() - run.started_at).total_seconds()
    if not run.container_id and age < _STARTING_GRACE_SECONDS:
        raise CaseBusy()
    if _container_running(run):
        raise CaseBusy()
    _mark_env_failed(run, case, 'worker lost')


def _write_case_file(host_dir, case, payload, run_id):
    project = case.project
    if project.storage_state:
        source = abs_under_root(project.storage_state)
        if source and os.path.isfile(source):
            target = os.path.join(host_dir, 'storage-state.json')
            shutil.copyfile(source, target)
            os.chmod(target, 0o600)
            payload['storage_state_path'] = '/work/storage-state.json'
    payload['run_id'] = run_id
    write_private(os.path.join(host_dir, 'case.json'), dumps_json(payload))


def _run_and_collect(run_id, host_dir, timeout):
    close_old_connections()
    container = None
    exit_code = -1
    error = ''
    try:
        client = _docker_client()
        client.ping()
        image = service_endpoints.UI_PLAYWRIGHT_IMAGE
        _ensure_image(client, image)
        run = UiRun.objects.filter(id=run_id).first()
        if run is None or run.status == 'stopped':
            return
        kwargs = _container_kwargs(run, image)
        container = client.containers.run(**kwargs)
        run.container_id = container.id or ''
        run.save(update_fields=['container_id'])
        run.refresh_from_db()
        if run.status == 'stopped':
            _remove_container(container)
            return
        try:
            waited = container.wait(timeout=timeout)
            exit_code = waited.get('StatusCode', 1) if isinstance(waited, dict) else 1
        except Exception as exc:
            error = 'wait timeout or docker error: %s' % exc
            _kill_container(run)
    except Exception as exc:
        logger.exception('UI job failed for run %s', run_id)
        error = str(exc)
    finally:
        _delete_secret_files(host_dir)
        _remove_container(container)
        _finish(run_id, host_dir, exit_code, error)
        close_old_connections()


def _finish(run_id, host_dir, exit_code, error):
    close_old_connections()
    run = UiRun.objects.filter(id=run_id).select_related('case').first()
    if run is None or run.status == 'stopped':
        return
    result_path = os.path.join(host_dir, 'result.json')
    result = None
    if os.path.isfile(result_path):
        try:
            with open(result_path, encoding='utf-8') as handle:
                result = parse_maybe_json(handle.read(), None)
        except OSError as exc:
            error = error or str(exc)
    if not isinstance(result, dict):
        result = {
            'version': 1,
            'conclusion': 'env_failed',
            'duration_ms': 0,
            'error': error or 'result.json missing',
            'steps': [],
        }
        run.status = 'failed'
    else:
        run.status = 'finished'
    conclusion = result.get('conclusion') or 'env_failed'
    if conclusion not in ('passed', 'failed', 'env_failed'):
        conclusion = 'env_failed'
    run.conclusion = conclusion
    run.exit_code = exit_code
    run.summary = dumps_json(result)
    run.finished_at = timezone.now()
    run.save(update_fields=['status', 'conclusion', 'exit_code', 'summary', 'finished_at'])
    if run.case_id and run.case is not None and run.case.status == 'running':
        run.case.status = conclusion
        run.case.save(update_fields=['status'])


def _mark_env_failed(run, case, message):
    summary = {
        'version': 1,
        'conclusion': 'env_failed',
        'duration_ms': 0,
        'error': message,
        'steps': [],
    }
    run.status = 'failed'
    run.conclusion = 'env_failed'
    run.summary = dumps_json(summary)
    run.finished_at = timezone.now()
    run.save(update_fields=['status', 'conclusion', 'summary', 'finished_at'])
    if case is not None and case.status == 'running':
        case.status = 'env_failed'
        case.save(update_fields=['status'])


def _container_kwargs(run, image):
    host_dir = abs_under_root(run.artifact_dir) or os.path.join(ui_root(), 'runs', str(run.id))
    kwargs = {
        'image': image,
        'detach': True,
        'name': run.container_name,
        'user': '0:0',
        'volumes': {host_dir: {'bind': '/work', 'mode': 'rw'}},
        'shm_size': service_endpoints.UI_JOB_SHM_SIZE or '1g',
        'mem_limit': service_endpoints.UI_JOB_MEM_LIMIT or '1g',
        'labels': {
            LABEL_ROLE: 'ui',
            LABEL_RUN: str(run.id),
            LABEL_CASE: str(run.case_id or ''),
        },
    }
    try:
        cpus = float(service_endpoints.UI_JOB_CPUS or 1)
    except (TypeError, ValueError):
        cpus = 1.0
    if cpus > 0:
        kwargs['nano_cpus'] = int(cpus * 1e9)
    if service_endpoints.BENCH_DOCKER_NETWORK:
        kwargs['network'] = service_endpoints.BENCH_DOCKER_NETWORK
    return kwargs


def _container_running(run):
    if not run.container_id and not run.container_name:
        return False
    try:
        client = _docker_client()
        container = client.containers.get(run.container_id or run.container_name)
        container.reload()
        return getattr(container, 'status', '') == 'running'
    except Exception:
        return False


def _kill_container(run):
    if not run.container_id and not run.container_name:
        return
    try:
        client = _docker_client()
        container = client.containers.get(run.container_id or run.container_name)
        container.kill()
    except Exception:
        logger.debug('kill ui container skipped', exc_info=True)


def _remove_container(container):
    if container is None:
        return
    try:
        container.remove(force=True)
    except Exception:
        logger.debug('remove ui container skipped', exc_info=True)


def _delete_secret_files(host_dir):
    for name in ('case.json', 'storage-state.json'):
        path = os.path.join(host_dir, name)
        try:
            if os.path.isfile(path):
                os.remove(path)
        except OSError:
            logger.debug('delete %s skipped', name, exc_info=True)


def _docker_client():
    import docker

    return docker.from_env()


def _image_exists(client, image):
    try:
        client.images.get(image)
        return True
    except Exception as exc:
        try:
            from docker.errors import ImageNotFound
        except ImportError:
            ImageNotFound = type(None)
        if isinstance(exc, ImageNotFound) or type(exc).__name__ == 'ImageNotFound':
            return False
        raise


def _ensure_image(client, image):
    if _image_exists(client, image):
        return
    dockerfile = os.path.join(settings.BASE_DIR, 'bench', 'ui', 'Dockerfile')
    if not os.path.isfile(dockerfile):
        raise RuntimeError('UI Playwright Dockerfile not found at %s' % dockerfile)
    logger.info('Building missing image %s', image)
    try:
        client.images.build(
            path=settings.BASE_DIR,
            dockerfile='bench/ui/Dockerfile',
            tag=image,
            rm=True,
        )
    except Exception as exc:
        raise RuntimeError('Failed to build UI image %s: %s' % (image, exc)) from exc
