"""Low-overhead asynchronous Mock call aggregation."""
from __future__ import annotations

import queue
import threading
import time
from datetime import datetime

from prometheus_client import Counter
from sqlalchemy import select

from app.models.native import MockCallMinute
from app.native_db import SessionLocal

_events = queue.Queue(maxsize=10000)
_stop = threading.Event()
_worker = None
_lock = threading.Lock()
mock_call_events_dropped = Counter(
    'test_platform_mock_call_events_dropped_total',
    'Mock call metric events dropped because the aggregation queue was full.',
)


def _bucket(value):
    return value.replace(second=0, microsecond=0)


def _normalize_source(source):
    return source if source in ('automation', 'benchmark', 'manual') else 'manual'


def _aggregate(events):
    result = {}
    for event in events:
        key = (
            event['bucket_start'], event['path'], event['method'],
            event['source'], event['status_code'],
        )
        item = result.setdefault(key, {'request_count': 0, 'error_count': 0, 'total_latency_ms': 0.0, 'max_latency_ms': 0.0})
        item['request_count'] += 1
        if event['status_code'] >= 400:
            item['error_count'] += 1
        item['total_latency_ms'] += event['latency_ms']
        item['max_latency_ms'] = max(item['max_latency_ms'], event['latency_ms'])
    return result


def flush_once(max_items=1000, wait_seconds=0.2):
    events = []
    try:
        first = _events.get(timeout=wait_seconds)
        if first is not None:
            events.append(first)
    except queue.Empty:
        return 0
    while len(events) < max_items:
        try:
            event = _events.get_nowait()
        except queue.Empty:
            break
        if event is not None:
            events.append(event)
    if not events:
        return 0
    aggregates = _aggregate(events)
    with SessionLocal.begin() as db:
        for key, values in aggregates.items():
            bucket_start, path, method, source, status_code = key
            row = db.scalar(select(MockCallMinute).where(
                MockCallMinute.bucket_start == bucket_start,
                MockCallMinute.path == path,
                MockCallMinute.method == method,
                MockCallMinute.source == source,
                MockCallMinute.status_code == status_code,
            ))
            if row is None:
                db.add(MockCallMinute(
                    bucket_start=bucket_start,
                    path=path,
                    method=method,
                    source=source,
                    status_code=status_code,
                    **values,
                ))
            else:
                row.request_count += values['request_count']
                row.error_count += values['error_count']
                row.total_latency_ms += values['total_latency_ms']
                row.max_latency_ms = max(row.max_latency_ms, values['max_latency_ms'])
    return len(events)


def _run():
    while not _stop.is_set():
        flush_once(max_items=1000, wait_seconds=1)
    while not _events.empty():
        if flush_once(max_items=1000, wait_seconds=0) == 0:
            break


def start_worker():
    global _worker
    with _lock:
        if _worker is not None and _worker.is_alive():
            return
        _stop.clear()
        _worker = threading.Thread(target=_run, name='mock-call-metrics', daemon=True)
        _worker.start()


def stop_worker():
    global _worker
    with _lock:
        worker = _worker
        _stop.set()
    if worker is not None:
        worker.join(timeout=3)
    with _lock:
        _worker = None


def record_mock_call(path, method, status_code, latency_ms, source='manual'):
    start_worker()
    try:
        _events.put_nowait({
            'bucket_start': _bucket(datetime.utcnow()),
            'path': str(path)[:256],
            'method': str(method or 'GET').upper()[:16],
            'source': _normalize_source(source),
            'status_code': int(status_code),
            'latency_ms': max(float(latency_ms), 0.0),
        })
    except queue.Full:
        mock_call_events_dropped.inc()
