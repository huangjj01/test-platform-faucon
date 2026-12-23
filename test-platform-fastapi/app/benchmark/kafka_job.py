"""Kafka benchmark execution through a one-off Kubernetes Job."""
from __future__ import annotations

import json
import logging
import os
import threading
import uuid
from datetime import datetime

from sqlalchemy import select

from app.auto_api.json_util import dumps_json
from app.benchmark.engines.wrk2 import duration_seconds
from app.benchmark.history import finish_execution, start_execution
from app.benchmark.kubernetes_jobs import KubernetesJobClient, job_name, normalize_job_resources
from app.models.native import BenchmarkTesting, BenchmarkWorker
from app.native_db import SessionLocal
from app.native_redis import redis_connection
from platform_config import service_endpoints

logger = logging.getLogger(__name__)


def _integer(value, field, minimum=0):
    try:
        result = int(str(value or '0'))
    except (TypeError, ValueError):
        raise ValueError('%s must be an integer' % field)
    if result < minimum:
        raise ValueError('%s must be >= %s' % (field, minimum))
    return result


def build_kafka_job_env(testing_detail, brokers=None):
    brokers = (
        brokers
        or getattr(service_endpoints, 'BENCH_KAFKA_BROKERS', '')
        or os.getenv('KAFKA_BOOTSTRAP', '')
        or ''
    ).strip()
    if not brokers:
        raise ValueError('Kafka brokers are not configured. Set BENCH_KAFKA_BROKERS.')
    topic = (testing_detail.get('topic') or '').strip()
    if not topic:
        raise ValueError('topic is required.')
    message = testing_detail.get('msg') or ''
    if not message:
        raise ValueError('msg is required.')
    count = _integer(testing_detail.get('count') or 1, 'count')
    threads = _integer(testing_detail.get('thread_ops') or 1, 'thread_ops', minimum=1)
    delay = _integer(testing_detail.get('delay') or 0, 'delay')
    headers = testing_detail.get('headers') or {}
    if isinstance(headers, str):
        try:
            headers = json.loads(headers) if headers.strip() else {}
        except ValueError:
            raise ValueError('headers must be a JSON object.')
    if not isinstance(headers, dict):
        raise ValueError('headers must be a JSON object.')
    duration = duration_seconds(testing_detail.get('duration') or '60s')
    return {
        'KAFKA_BROKERS': brokers,
        'KAFKA_TOPIC': topic,
        'KAFKA_MESSAGE': str(message),
        'KAFKA_KEY': str(testing_detail.get('key') or ''),
        'KAFKA_HEADERS_JSON': json.dumps(headers, ensure_ascii=False, sort_keys=True),
        'KAFKA_COUNT': str(count),
        'KAFKA_THREADS': str(threads),
        'KAFKA_DELAY_MS': str(delay),
        'KAFKA_DURATION_SECONDS': str(duration),
    }


def parse_kafka_result(raw):
    try:
        result = json.loads(raw or '')
    except (TypeError, ValueError):
        return {'status': 'failed', 'parse_error': 'invalid Kafka Job JSON', 'raw': raw or ''}
    if not isinstance(result, dict):
        return {'status': 'failed', 'parse_error': 'Kafka Job result must be an object', 'raw': raw or ''}
    result.setdefault('status', 'finished' if not result.get('failed') else 'failed')
    if result.get('status') not in ('finished', 'failed'):
        result['status'] = 'failed'
    return result


def _image():
    return getattr(service_endpoints, 'BENCH_KAFKA_IMAGE', '') or 'test-platform/bench-kafka:local'


def _timeout(detail, env):
    try:
        pad = int(getattr(service_endpoints, 'BENCH_JOB_TIMEOUT_PAD', 30) or 30)
    except (TypeError, ValueError):
        pad = 30
    if env['KAFKA_COUNT'] == '0':
        return int(env['KAFKA_DURATION_SECONDS']) + pad
    try:
        configured = int(getattr(service_endpoints, 'BENCH_KAFKA_TIMEOUT_SECONDS', 300) or 300)
    except (TypeError, ValueError):
        configured = 300
    return max(configured, pad + 1)


def start_kafka_job(name, testing_detail):
    env = build_kafka_job_env(testing_detail)
    run_id = uuid.uuid4().hex
    start_execution(name, run_id, 'kafka')
    timeout = _timeout(testing_detail, env)
    _set_case_running(name, run_id, timeout + 900)
    threading.Thread(
        target=_run_kafka_job,
        args=(name, run_id, timeout, env, normalize_job_resources(testing_detail)),
        daemon=True,
    ).start()
    return run_id


def _run_kafka_job(name, run_id, timeout, env, resources):
    client = None
    try:
        client = KubernetesJobClient(bench_type='kafka')
        client.create(run_id, _image(), env, timeout, resources=resources)
        with SessionLocal.begin() as db:
            db.add(BenchmarkWorker(
                run_id=run_id,
                bench_type='kafka',
                container_id='k8s-job:%s' % job_name(run_id, 'kafka'),
                container_name=job_name(run_id, 'kafka'),
                host='kubernetes',
                port=0,
                status='running',
            ))
        raw, exit_code, wait_error = client.wait(run_id, timeout)
        _finish_kafka_job(name, run_id, raw, exit_code, wait_error)
    except Exception as exc:
        logger.exception('Kubernetes Kafka bench Job failed for %s', name)
        _finish_kafka_job(name, run_id, '', -1, str(exc))
    finally:
        if client is not None:
            try:
                client.delete(run_id)
            except Exception:
                logger.debug('Kafka Job cleanup skipped for %s', run_id, exc_info=True)


def stop_kafka_job(name, testing_detail=None):
    detail = testing_detail or _get_testing(name) or {}
    run_id = detail.get('run_id')
    if run_id:
        try:
            KubernetesJobClient(bench_type='kafka').delete(run_id)
        except Exception:
            logger.debug('Kafka Job deletion skipped for %s', run_id, exc_info=True)
    _write_case(name, 'stopped', {
        'engine': 'kafka',
        'status': 'stopped',
        'message': 'cancelled',
        'finished_at': datetime.utcnow().isoformat(),
    })
    finish_execution(run_id, 'stopped', {
        'engine': 'kafka', 'status': 'stopped', 'message': 'cancelled',
    })
    _mark_workers_stopped(run_id)
    _clear_lock(name)
    return True


def _finish_kafka_job(name, run_id, raw, exit_code, wait_error):
    case = _get_case(name)
    if case is not None and case.status != 'stopped':
        result = parse_kafka_result(raw)
        result.update({
            'engine': 'kafka',
            'exit_code': exit_code,
            'finished_at': datetime.utcnow().isoformat(),
            'raw': raw,
        })
        if wait_error:
            result['parse_error'] = wait_error
            result['status'] = 'failed'
        _write_case(name, result['status'], result)
        finish_execution(run_id, result['status'], result)
    _mark_workers_stopped(run_id)
    _clear_lock(name)


def _get_testing(name):
    with SessionLocal() as db:
        row = db.scalar(select(BenchmarkTesting).where(BenchmarkTesting.name == name))
        if row is None:
            return None
        return {
            'run_id': row.run_id,
            'status': row.status,
            'job_cpu_request': row.job_cpu_request,
            'job_cpu_limit': row.job_cpu_limit,
            'job_memory_request': row.job_memory_request,
            'job_memory_limit': row.job_memory_limit,
        }


def _get_case(name):
    with SessionLocal() as db:
        return db.scalar(select(BenchmarkTesting).where(BenchmarkTesting.name == name))


def _set_case_running(name, run_id, ttl):
    with SessionLocal.begin() as db:
        row = db.scalar(select(BenchmarkTesting).where(BenchmarkTesting.name == name))
        if row is None:
            raise RuntimeError('case not found')
        row.status = 'running'
        row.run_id = run_id
        row.result = dumps_json({'engine': 'kafka', 'status': 'running', 'message': 'preparing'})
        row.updated_time = datetime.utcnow()
    try:
        redis_connection.set(name, '1', ex=ttl)
    except Exception:
        logger.debug('redis lock skipped for %s', name)


def _write_case(name, status, result):
    with SessionLocal.begin() as db:
        row = db.scalar(select(BenchmarkTesting).where(BenchmarkTesting.name == name))
        if row is None:
            return
        row.status = status
        row.result = dumps_json(result)
        row.updated_time = datetime.utcnow()


def _mark_workers_stopped(run_id):
    if not run_id:
        return
    with SessionLocal.begin() as db:
        workers = db.scalars(
            select(BenchmarkWorker).where(
                BenchmarkWorker.run_id == run_id,
                BenchmarkWorker.status == 'running',
            )
        ).all()
        for worker in workers:
            worker.status = 'stopped'


def _clear_lock(name):
    try:
        redis_connection.delete(name)
    except Exception:
        logger.debug('redis unlock skipped for %s', name)
