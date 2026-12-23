"""Read-only dashboard aggregates for automation, benchmark, and Mock activity."""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select

from app.models.native import AutoApiRun, BenchmarkExecution, MockApiInfo, MockCallMinute
from app.dma.db import Run as DmaRun
from app.native_auth import current_user
from app.native_db import SessionLocal

router = APIRouter(prefix='/api/dashboard', tags=['dashboard'])
_cache = {}
_cache_lock = threading.Lock()
_CACHE_SECONDS = 30


def _window(value):
    options = {'24h': timedelta(hours=24), '7d': timedelta(days=7), '30d': timedelta(days=30)}
    if value not in options:
        raise HTTPException(400, 'range must be 24h, 7d, or 30d.')
    end = datetime.utcnow()
    return end - options[value], end


def _team_scope(user, team_id):
    if user.get('role') == 'admin':
        return int(team_id) if team_id is not None else None
    return user.get('team_id')


def _json_value(raw):
    if not raw:
        return None
    try:
        return json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        return None


def _automation_result(run):
    summary = _json_value(run.summary)
    if isinstance(summary, dict):
        status = summary.get('status')
    elif isinstance(summary, list):
        statuses = [item.get('status') for item in summary if isinstance(item, dict)]
        status = 'Failed' if any(item == 'Failed' for item in statuses) else ('PASS' if statuses else None)
    else:
        status = None
    if status is None and run.status == 'running':
        return 'running'
    return 'passed' if str(status).upper() == 'PASS' else ('failed' if status else run.status)


def _duration_seconds(started, finished):
    if not started or not finished:
        return 0
    return max((finished - started).total_seconds(), 0)


def _dma_counts(rows):
    counts = {'total': len(rows), 'passed': 0, 'failed': 0, 'running': 0}
    for row in rows:
        state = str(row.state or '').upper()
        if state == 'PASSED':
            counts['passed'] += 1
        elif state in ('QUEUED', 'RUNNING'):
            counts['running'] += 1
        else:
            counts['failed'] += 1
    return counts


def _bucket(started, use_hours):
    if use_hours:
        return started.replace(minute=0, second=0, microsecond=0)
    return started.replace(hour=0, minute=0, second=0, microsecond=0)


def _overview(range_name, team_id, user):
    start, end = _window(range_name)
    scope = _team_scope(user, team_id)
    with SessionLocal() as db:
        auto_query = select(AutoApiRun).where(
            AutoApiRun.started_at >= start,
            AutoApiRun.started_at <= end,
        )
        if scope is not None:
            auto_query = auto_query.where(AutoApiRun.team_id == scope)
        auto_runs = db.scalars(auto_query.order_by(AutoApiRun.started_at.desc())).all()
        bench_runs = db.scalars(
            select(BenchmarkExecution)
            .where(BenchmarkExecution.started_at >= start, BenchmarkExecution.started_at <= end)
            .order_by(BenchmarkExecution.started_at.desc())
        ).all()
        dma_query = select(DmaRun).where(DmaRun.created >= start, DmaRun.created <= end)
        if user.get('role') != 'admin':
            dma_query = dma_query.where(DmaRun.owner == user.get('id'))
        dma_runs = db.scalars(dma_query.order_by(DmaRun.created.desc())).all()
        mock_rows = db.scalars(
            select(MockCallMinute).where(MockCallMinute.bucket_start >= start, MockCallMinute.bucket_start <= end)
        ).all()
        configured_mocks = db.scalar(select(func.count()).select_from(MockApiInfo)) or 0

    auto_counts = {'total': len(auto_runs), 'passed': 0, 'failed': 0, 'running': 0}
    auto_duration = 0
    for run in auto_runs:
        result = _automation_result(run)
        if result in auto_counts:
            auto_counts[result] += 1
        if result in ('passed', 'failed'):
            auto_duration += _duration_seconds(run.started_at, run.finished_at)
    auto_completed = auto_counts['passed'] + auto_counts['failed']

    perf_counts = {'total': len(bench_runs), 'passed': 0, 'failed': 0, 'running': 0}
    perf_requests = 0
    perf_rps = []
    perf_latency = []
    perf_errors = 0
    for run in bench_runs:
        status = str(run.status or '').lower()
        if status in ('finished', 'pass', 'passed'):
            perf_counts['passed'] += 1
        elif status in ('running', 'queued', 'stopping'):
            perf_counts['running'] += 1
        else:
            perf_counts['failed'] += 1
        perf_requests += run.requests or 0
        if run.rps is not None:
            perf_rps.append(run.rps)
        if run.latency_avg_ms is not None:
            perf_latency.append(run.latency_avg_ms)
        perf_errors += run.error_count or 0
    dma_counts = _dma_counts(dma_runs)

    mock_calls = sum(item.request_count or 0 for item in mock_rows)
    mock_errors = sum(item.error_count or 0 for item in mock_rows)
    mock_by_path = {}
    for item in mock_rows:
        entry = mock_by_path.setdefault(item.path, {'path': item.path, 'calls': 0, 'errors': 0})
        entry['calls'] += item.request_count or 0
        entry['errors'] += item.error_count or 0

    completed = auto_completed + perf_counts['passed'] + perf_counts['failed'] + dma_counts['passed'] + dma_counts['failed']
    passed = auto_counts['passed'] + perf_counts['passed'] + dma_counts['passed']
    trend = {}
    use_hours = range_name == '24h'
    for run in auto_runs:
        key = _bucket(run.started_at, use_hours)
        item = trend.setdefault(key, {'bucket': key.isoformat(), 'automation': 0, 'performance': 0, 'dma': 0, 'mock_calls': 0})
        item['automation'] += 1
    for run in bench_runs:
        key = _bucket(run.started_at, use_hours)
        item = trend.setdefault(key, {'bucket': key.isoformat(), 'automation': 0, 'performance': 0, 'dma': 0, 'mock_calls': 0})
        item['performance'] += 1
    for run in dma_runs:
        key = _bucket(run.created, use_hours)
        item = trend.setdefault(key, {'bucket': key.isoformat(), 'automation': 0, 'performance': 0, 'dma': 0, 'mock_calls': 0})
        item['dma'] += 1
    for row in mock_rows:
        key = _bucket(row.bucket_start, use_hours)
        item = trend.setdefault(key, {'bucket': key.isoformat(), 'automation': 0, 'performance': 0, 'dma': 0, 'mock_calls': 0})
        item['mock_calls'] += row.request_count or 0

    recent = []
    for run in auto_runs[:10]:
        recent.append({
            'type': 'automation', 'name': run.case_name or run.group, 'status': _automation_result(run),
            'started_at': run.started_at.isoformat() if run.started_at else None,
            'finished_at': run.finished_at.isoformat() if run.finished_at else None,
        })
    for run in bench_runs[:10]:
        recent.append({
            'type': 'performance', 'name': run.case_name, 'status': run.status,
            'started_at': run.started_at.isoformat() if run.started_at else None,
            'finished_at': run.finished_at.isoformat() if run.finished_at else None,
        })
    for run in dma_runs[:10]:
        recent.append({
            'type': 'dma', 'name': ', '.join(item.get('name', '') for item in (run.snapshot or [])[:3]) or f'DMA Run {run.id}',
            'status': str(run.state or '').lower(),
            'started_at': run.created.isoformat() if run.created else None,
            'finished_at': None,
        })
    recent.sort(key=lambda item: item.get('started_at') or '', reverse=True)

    return {
        'window': {'from': start.isoformat(), 'to': end.isoformat(), 'timezone': 'Asia/Shanghai', 'range': range_name},
        'overview': {
            'total_runs': auto_counts['total'] + perf_counts['total'] + dma_counts['total'],
            'success_rate': round((passed / completed) * 100, 2) if completed else 0,
            'running': auto_counts['running'] + perf_counts['running'] + dma_counts['running'],
            'failed': auto_counts['failed'] + perf_counts['failed'] + dma_counts['failed'],
        },
        'automation': {
            **auto_counts,
            'success_rate': round((auto_counts['passed'] / auto_completed) * 100, 2) if auto_completed else 0,
            'avg_duration_seconds': round(auto_duration / auto_completed, 2) if auto_completed else 0,
        },
        'performance': {
            **perf_counts,
            'requests': perf_requests,
            'avg_rps': round(sum(perf_rps) / len(perf_rps), 2) if perf_rps else 0,
            'avg_latency_ms': round(sum(perf_latency) / len(perf_latency), 2) if perf_latency else 0,
            'errors': perf_errors,
            'error_rate': round((perf_errors / perf_requests) * 100, 2) if perf_requests else 0,
        },
        'dma': {
            **dma_counts,
            'success_rate': round((dma_counts['passed'] / (dma_counts['passed'] + dma_counts['failed'])) * 100, 2)
            if dma_counts['passed'] + dma_counts['failed'] else 0,
        },
        'mock': {
            'configured': configured_mocks,
            'calls': mock_calls,
            'errors': mock_errors,
            'success': mock_calls - mock_errors,
            'error_rate': round((mock_errors / mock_calls) * 100, 2) if mock_calls else 0,
            'top_paths': sorted(mock_by_path.values(), key=lambda item: item['calls'], reverse=True)[:10],
        },
        'trend': [trend[key] for key in sorted(trend)],
        'recent_runs': recent[:20],
    }


@router.get('/overview')
def overview(
    range: str = Query('7d'),
    team_id: Optional[int] = None,
    user=Depends(current_user),
):
    key = (user.get('id'), user.get('role'), user.get('team_id'), team_id, range)
    now = time.monotonic()
    with _cache_lock:
        cached = _cache.get(key)
        if cached and now - cached[0] < _CACHE_SECONDS:
            return {'code': 200, 'message': 'success', 'data': cached[1]}
    data = _overview(range, team_id, user)
    with _cache_lock:
        _cache[key] = (now, data)
    return {'code': 200, 'message': 'success', 'data': data}
