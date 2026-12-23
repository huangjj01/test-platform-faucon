"""FastAPI benchmark APIs, including the legacy /benchmark paths used by Vue."""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.benchmark.kubernetes_jobs import DEFAULT_JOB_RESOURCES
from app.benchmark.manager import BenchmarkManager
from app.common.consul_client import get_bench_types
from app.config import settings
from app.models.native import BenchmarkBusiness, BenchmarkBusinessCfg, BenchmarkTesting
from app.native_auth import current_user
from app.native_db import SessionLocal

router = APIRouter(tags=['benchmark'])
job_router = APIRouter(prefix='/api/benchmark', tags=['benchmark'])
legacy_router = APIRouter(prefix='/benchmark', tags=['benchmark'])
manager = BenchmarkManager()


class JobRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    target: str = Field(min_length=1, max_length=2048)
    users: int = Field(default=1, ge=1)
    duration: int = Field(default=60, ge=1)
    job_cpu_request: str = DEFAULT_JOB_RESOURCES['cpu_request']
    job_cpu_limit: str = DEFAULT_JOB_RESOURCES['cpu_limit']
    job_memory_request: str = DEFAULT_JOB_RESOURCES['memory_request']
    job_memory_limit: str = DEFAULT_JOB_RESOURCES['memory_limit']


def _job_payload(row):
    result = {}
    if row.result:
        try:
            result = json.loads(row.result)
        except (TypeError, ValueError):
            result = {'raw': row.result}
    return {
        'id': row.id,
        'name': row.name,
        'target': row.urls,
        'users': int(row.threads or 1) if str(row.threads or '1').isdigit() else 1,
        'duration': row.duration,
        'state': (row.status or 'init').upper(),
        'result': result,
        'job_resources': {
            'requests': {
                'cpu': row.job_cpu_request,
                'memory': row.job_memory_request,
            },
            'limits': {
                'cpu': row.job_cpu_limit,
                'memory': row.job_memory_limit,
            },
        },
        'created_at': row.create_time.isoformat() if row.create_time else None,
    }


def _serialize_case(row):
    payload = {
        'id': row.id,
        'name': row.name,
        'biz_name': row.biz_name,
        'bench_type': row.bench_type,
        'status': row.status,
        'result': row.result,
        'msg': row.msg,
        'headers': row.headers,
        'count': row.count,
        'delay': row.delay,
        'thread_ops': row.thread_ops,
        'topic': row.topic,
        'http_type': row.http_type,
        'file': row.file,
        'instance': row.instance,
        'threads': row.threads,
        'duration': row.duration,
        'connections': row.connections,
        'qps': row.qps,
        'urls': row.urls,
        'run_id': row.run_id,
        'job_cpu_request': row.job_cpu_request,
        'job_cpu_limit': row.job_cpu_limit,
        'job_memory_request': row.job_memory_request,
        'job_memory_limit': row.job_memory_limit,
        'create_time': row.create_time.isoformat() if row.create_time else None,
        'updated_time': row.updated_time.isoformat() if row.updated_time else None,
    }
    if row.bench_type == 'kafka':
        payload['key'] = row.key
    return payload


def _get_by_id_or_name(db, key):
    row = db.get(BenchmarkTesting, key)
    if row is None:
        row = db.scalar(select(BenchmarkTesting).where(BenchmarkTesting.name == key))
    return row


def _case_defaults(bench_type, data):
    defaults = {
        'bench_type': bench_type,
        'biz_name': data.get('biz_name', ''),
        'instance': data.get('instance', ''),
        'msg': data.get('msg', ''),
        'headers': data.get('headers', ''),
        'job_cpu_request': data.get('job_cpu_request', DEFAULT_JOB_RESOURCES['cpu_request']),
        'job_cpu_limit': data.get('job_cpu_limit', DEFAULT_JOB_RESOURCES['cpu_limit']),
        'job_memory_request': data.get('job_memory_request', DEFAULT_JOB_RESOURCES['memory_request']),
        'job_memory_limit': data.get('job_memory_limit', DEFAULT_JOB_RESOURCES['memory_limit']),
    }
    if bench_type == 'http':
        defaults.update({
            'threads': str(data.get('threads', '')),
            'duration': str(data.get('duration', '')),
            'connections': str(data.get('connections', '')),
            'qps': str(data.get('qps', data.get('retard', ''))),
            'urls': data.get('urls', ''),
            'http_type': data.get('http_type', ''),
        })
    elif bench_type == 'kafka':
        defaults.update({
            'topic': data.get('topic', ''),
            'count': str(data.get('count') or '0'),
            'delay': str(data.get('delay') or '0'),
            'key': data.get('key', ''),
            'thread_ops': str(data.get('thread_ops', '')),
        })
    return defaults


@job_router.post('/jobs', status_code=202)
def create_job(payload: JobRequest, user=Depends(current_user)):
    job_id = str(uuid.uuid4())
    with SessionLocal.begin() as db:
        existing = db.scalar(select(BenchmarkTesting).where(BenchmarkTesting.name == payload.name))
        if existing is not None:
            raise HTTPException(409, 'Job name already exists')
        row = BenchmarkTesting(
            id=job_id,
            name=payload.name,
            bench_type='http',
            status='queued',
            urls=payload.target,
            threads=str(payload.users),
            duration=str(payload.duration),
            connections='10',
            http_type='GET',
            job_cpu_request=payload.job_cpu_request,
            job_cpu_limit=payload.job_cpu_limit,
            job_memory_request=payload.job_memory_request,
            job_memory_limit=payload.job_memory_limit,
            result=json.dumps({'state': 'QUEUED'}, ensure_ascii=False),
        )
        db.add(row)
        db.flush()
        data = _job_payload(row)
    try:
        manager.exec_testing(payload.name)
    except Exception:
        pass
    return {'code': 200, 'data': data}


@job_router.get('/jobs')
def list_jobs(user=Depends(current_user)):
    with SessionLocal() as db:
        rows = db.scalars(select(BenchmarkTesting).order_by(BenchmarkTesting.create_time.desc())).all()
        data = [_job_payload(row) for row in rows]
    return {'code': 200, 'data': data}


@job_router.get('/jobs/{job_id}')
def get_job(job_id: str, user=Depends(current_user)):
    with SessionLocal() as db:
        row = _get_by_id_or_name(db, job_id)
        if row is None:
            raise HTTPException(404, 'Job not found')
        data = _job_payload(row)
    return {'code': 200, 'data': data}


@job_router.post('/jobs/{job_id}/stop')
def stop_job(job_id: str, user=Depends(current_user)):
    with SessionLocal() as db:
        row = _get_by_id_or_name(db, job_id)
        if row is None:
            raise HTTPException(404, 'Job not found')
        name = row.name
    manager.send_stop(name)
    with SessionLocal() as db:
        row = _get_by_id_or_name(db, job_id)
        data = _job_payload(row)
    return {'code': 200, 'data': data}


@legacy_router.post('/addBenchmarkTesing')
def add_benchmark_test(payload: dict, selectedOption: str = Query(...), user=Depends(current_user)):
    name = payload.get('name')
    if not name or selectedOption not in ('http', 'kafka', 'locust'):
        raise HTTPException(400, 'name and bench_type are required.')
    if manager.is_running(name):
        raise HTTPException(400, '执行中，不能修改')
    defaults = _case_defaults(selectedOption, payload)
    with SessionLocal.begin() as db:
        existing = db.scalar(select(BenchmarkTesting).where(BenchmarkTesting.name == name))
        if existing and existing.bench_type != selectedOption:
            raise HTTPException(400, '该用例名称已存在且跟当前压测分类不符，请更换名称')
        if existing is None:
            row = BenchmarkTesting(id=str(uuid.uuid4()), name=name, status='init', **defaults)
            db.add(row)
        else:
            for key, value in defaults.items():
                setattr(existing, key, value)
            existing.updated_time = datetime.utcnow()
    return {'code': 200, 'message': 'success'}


@legacy_router.get('/getBenchmarkTestings')
def legacy_list(
    user=Depends(current_user),
    selectedOption: Optional[str] = None,
    name: Optional[str] = None,
    biz_name: Optional[str] = None,
    page: int = Query(1, ge=1),
    size: int = Query(10, ge=1, le=200),
):
    with SessionLocal() as db:
        query = select(BenchmarkTesting)
        count_query = select(func.count()).select_from(BenchmarkTesting)
        if name:
            query = query.where(BenchmarkTesting.name == name)
            count_query = count_query.where(BenchmarkTesting.name == name)
        if selectedOption:
            query = query.where(BenchmarkTesting.bench_type == selectedOption)
            count_query = count_query.where(BenchmarkTesting.bench_type == selectedOption)
        if biz_name:
            query = query.where(BenchmarkTesting.biz_name == biz_name)
            count_query = count_query.where(BenchmarkTesting.biz_name == biz_name)
        total = db.scalar(count_query) or 0
        rows = db.scalars(
            query.order_by(BenchmarkTesting.create_time.desc()).offset((page - 1) * size).limit(size)
        ).all()
        data = [_serialize_case(row) for row in rows]
    return {'code': 200, 'message': 'success', 'data': data, 'totalAccount': total}


@legacy_router.get('/delTesting')
def delete_benchmark(name: str, user=Depends(current_user)):
    if manager.is_running(name):
        raise HTTPException(400, '执行中，不能删除')
    file_path = manager.get_file(name)
    if file_path:
        full = os.path.join(settings.media_root, file_path)
        if os.path.isfile(full):
            os.remove(full)
    with SessionLocal.begin() as db:
        row = db.scalar(select(BenchmarkTesting).where(BenchmarkTesting.name == name))
        if row is not None:
            db.delete(row)
    return {'code': 200, 'message': 'success'}


@legacy_router.get('/execTesting')
def execute_benchmark(name: str, user=Depends(current_user)):
    testing_detail = manager.get_testing(name)
    if not testing_detail:
        raise HTTPException(404, 'case not found.')
    try:
        result = manager.exec_testing(name)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(400, str(exc))
    if result is False:
        raise HTTPException(400, '请检查instance是否过期或者是否重复执行')
    payload = {'code': 200, 'message': 'success'}
    if isinstance(result, str):
        payload['data'] = {'run_id': result}
    return payload


@legacy_router.get('/getResult')
def legacy_result(name: str, user=Depends(current_user)):
    with SessionLocal() as db:
        row = db.scalar(select(BenchmarkTesting).where(BenchmarkTesting.name == name))
        raw = row.result if row else None
    result = None
    if raw:
        try:
            result = json.loads(raw)
        except (TypeError, ValueError):
            result = raw
    return {'code': 200, 'message': 'success', 'result': result}


@legacy_router.get('/sendStop')
@legacy_router.get('/terminateTesting')
def legacy_stop(name: str, user=Depends(current_user)):
    manager.send_stop(name)
    return {'code': 200, 'message': 'success'}


@legacy_router.get('/getBenchType')
def bench_types(user=Depends(current_user)):
    return {'code': 200, 'message': 'success', 'list': get_bench_types()}


@legacy_router.get('/getBenchmarkHostList')
def host_list(user=Depends(current_user)):
    return {'code': 200, 'message': 'success', 'list': ['local-docker']}


@legacy_router.get('/getHostListGo')
def host_list_go(user=Depends(current_user)):
    return {'code': 200, 'message': 'success', 'list': manager.get_host_go()}


@legacy_router.get('/locustHost')
def host_list_locust(user=Depends(current_user)):
    return {'code': 200, 'message': 'success', 'list': manager.get_host_locust()}


@legacy_router.get('/expansion')
def expansion(bench_type: str, replicas: int, user=Depends(current_user)):
    if bench_type == 'http':
        return {
            'code': 200,
            'message': 'HTTP jobs start a container on execute; expansion is not required.',
            'run_id': '',
            'instances': ['local-docker'],
        }
    from app.benchmark import docker_scale
    try:
        run_id, workers = docker_scale.scale(bench_type, int(replicas))
    except Exception as exc:
        raise HTTPException(400, str(exc))
    return {'code': 200, 'message': 'success', 'run_id': run_id, 'instances': [worker.host for worker in workers]}


@legacy_router.get('/addBiz')
def add_biz(biz_name: str, user=Depends(current_user)):
    with SessionLocal.begin() as db:
        existing = db.scalar(select(BenchmarkBusiness).where(BenchmarkBusiness.biz_name == biz_name))
        if existing is None:
            db.add(BenchmarkBusiness(biz_name=biz_name))
    return {'code': 200, 'message': 'success'}


@legacy_router.get('/getBizList')
def get_biz_list(user=Depends(current_user)):
    with SessionLocal() as db:
        rows = db.scalars(select(BenchmarkBusiness)).all()
        data = [{'biz_name': row.biz_name} for row in rows]
    return {'code': 200, 'message': 'success', 'list': data}


@legacy_router.get('/getBenchmarkBusinessCfg')
def list_cfg(user=Depends(current_user), c: Optional[str] = None, page: int = 1, size: int = 10):
    with SessionLocal() as db:
        query = select(BenchmarkBusinessCfg)
        count_query = select(func.count()).select_from(BenchmarkBusinessCfg)
        if c:
            query = query.where(BenchmarkBusinessCfg.biz_name == c)
            count_query = count_query.where(BenchmarkBusinessCfg.biz_name == c)
        total = db.scalar(count_query) or 0
        rows = db.scalars(query.order_by(BenchmarkBusinessCfg.create_time.desc()).offset((page - 1) * size).limit(size)).all()
        data = [{
            'id': row.id,
            'biz_name': row.biz_name,
            'path': row.path,
            'file': row.file,
        } for row in rows]
    return {'code': 200, 'message': 'success', 'data': data, 'totalAccount': total}


@legacy_router.get('/delBenchmarkBusinessCfg')
def del_cfg(file: str, user=Depends(current_user)):
    full = os.path.join(settings.media_root, file)
    if os.path.isfile(full):
        os.remove(full)
    with SessionLocal.begin() as db:
        rows = db.scalars(select(BenchmarkBusinessCfg).where(BenchmarkBusinessCfg.file == file)).all()
        for row in rows:
            db.delete(row)
    return {'code': 200, 'message': 'success'}


@legacy_router.post('/uploadFile')
async def upload_file(
    user=Depends(current_user),
    file: UploadFile = File(...),
    biz_name: str = Form('default'),
    name: Optional[str] = Form(None),
    path: str = Form(''),
):
    relative = os.path.join(biz_name, path.strip('/'), file.filename).replace('\\', '/')
    dest = os.path.join(settings.media_root, relative)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    content = await file.read()
    with open(dest, 'wb') as handle:
        handle.write(content)
    if name:
        manager.update_testing_state(name, file=relative)
    else:
        with SessionLocal.begin() as db:
            row = db.scalar(select(BenchmarkBusinessCfg).where(BenchmarkBusinessCfg.file == relative))
            if row is None:
                db.add(BenchmarkBusinessCfg(biz_name=biz_name, path=os.path.join(biz_name, path).replace('\\', '/'), file=relative))
            else:
                row.biz_name = biz_name
                row.path = os.path.join(biz_name, path).replace('\\', '/')
    return {'code': 200, 'message': 'success'}


router.include_router(job_router)
router.include_router(legacy_router)
