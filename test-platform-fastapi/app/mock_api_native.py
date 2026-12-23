"""Native Mock admin APIs and public path matching."""
from __future__ import annotations

import json
import time
from time import perf_counter
from datetime import datetime

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy import func, select

from app.models.native import MockApiInfo
from app.mock_metrics import record_mock_call
from app.native_auth import current_user
from app.native_db import SessionLocal

router = APIRouter(tags=['mock'])
admin_router = APIRouter(prefix='/api/mock', tags=['mock'])


def _serialize(row):
    return {
        'id': row.id,
        'path': row.path,
        'response': row.response,
        'status': row.status,
        'delay': row.delay,
        'create_time': row.create_time.isoformat() if row.create_time else None,
        'updated_time': row.updated_time.isoformat() if row.updated_time else None,
    }


@admin_router.get('/getMockApiInfo')
def list_mock(
    user=Depends(current_user),
    path: Optional[str] = None,
    page: int = Query(1, ge=1),
    size: int = Query(10, ge=1, le=200),
):
    with SessionLocal() as db:
        query = select(MockApiInfo)
        count_query = select(func.count()).select_from(MockApiInfo)
        if path:
            query = query.where(MockApiInfo.path == path)
            count_query = count_query.where(MockApiInfo.path == path)
        total = db.scalar(count_query) or 0
        rows = db.scalars(
            query.order_by(MockApiInfo.create_time.desc()).offset((page - 1) * size).limit(size)
        ).all()
        data = [_serialize(row) for row in rows]
    return {'code': 0, 'msg': 'success', 'data': {'list': data, 'totalAccount': total}}


@admin_router.post('/mockApiInfo/add')
def add_mock(payload: dict, user=Depends(current_user)):
    if user.get('role') != 'admin':
        raise HTTPException(403, 'Admin required')
    path = payload.get('path')
    response = payload.get('response')
    if not path or response is None:
        raise HTTPException(400, 'Invalid request body.')
    if isinstance(response, (dict, list)):
        response = json.dumps(response, ensure_ascii=False)
    status = int(payload.get('status') or 200)
    delay = payload.get('delay')
    delay = int(delay) if delay not in (None, '') else None
    with SessionLocal.begin() as db:
        row = db.scalar(select(MockApiInfo).where(MockApiInfo.path == path))
        now = datetime.utcnow()
        if row is None:
            row = MockApiInfo(path=path, response=response, status=status, delay=delay, create_time=now, updated_time=now)
            db.add(row)
        else:
            row.response = response
            row.status = status
            row.delay = delay
            row.updated_time = now
        db.flush()
        data = {'id': row.id, 'path': row.path}
    return {'code': 0, 'msg': 'success', 'data': data}


@admin_router.post('/mockApiInfo/del')
def del_mock(body: dict, user=Depends(current_user)):
    if user.get('role') != 'admin':
        raise HTTPException(403, 'Admin required')
    path = body.get('path')
    mock_id = body.get('id')
    with SessionLocal.begin() as db:
        row = None
        if path:
            row = db.scalar(select(MockApiInfo).where(MockApiInfo.path == path))
        elif mock_id:
            row = db.get(MockApiInfo, mock_id)
        if row is not None:
            db.delete(row)
    return {'code': 0, 'msg': 'success'}


RESERVED_PATHS = {'/prometheus', '/metrics', '/health', '/favicon.ico', '/undefined', '/', '/openapi.json', '/docs', '/redoc'}


def serve_mock_path(path, method='GET', source='manual'):
    if path in RESERVED_PATHS:
        return JSONResponse({'code': 200, 'message': 'success'})
    started = perf_counter()
    status_code = 500
    try:
        with SessionLocal() as db:
            row = db.scalar(select(MockApiInfo).where(MockApiInfo.path == path))
            if row is None:
                status_code = 404
                return JSONResponse({'code': 403, 'message': 'Mock path not configured.'}, status_code=404)
            data, status, delay = row.response, row.status, row.delay
        if delay:
            time.sleep(delay / 1000)
        status_code = status
        try:
            payload = json.loads(data)
        except (TypeError, ValueError):
            return JSONResponse({'raw': data}, status_code=status)
        return JSONResponse(payload, status_code=status)
    finally:
        record_mock_call(
            path, method, status_code, (perf_counter() - started) * 1000, source,
        )


@router.api_route('/pfa/{full_path:path}', methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE'], include_in_schema=False)
def serve_pfa(full_path: str, request: Request):
    return serve_mock_path(
        request.url.path,
        request.method,
        request.headers.get('X-Test-Platform-Source', 'manual'),
    )


router.include_router(admin_router)
