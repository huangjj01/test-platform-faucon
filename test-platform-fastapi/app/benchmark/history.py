"""Persist benchmark execution history without changing the existing case result."""
from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import select

from app.models.native import BenchmarkExecution, BenchmarkTesting
from app.native_db import SessionLocal


def start_execution(name, run_id, bench_type):
    now = datetime.utcnow()
    with SessionLocal.begin() as db:
        case = db.scalar(select(BenchmarkTesting).where(BenchmarkTesting.name == name))
        row = BenchmarkExecution(
            benchmark_id=case.id if case else None,
            case_name=name,
            run_id=run_id,
            bench_type=bench_type,
            status='running',
            started_at=now,
            created_at=now,
        )
        db.add(row)
        db.flush()
        return row.id


def finish_execution(run_id, status, result):
    if not run_id:
        return
    with SessionLocal.begin() as db:
        row = db.scalar(select(BenchmarkExecution).where(BenchmarkExecution.run_id == run_id))
        if row is None:
            return
        now = datetime.utcnow()
        metrics = (result.get('metrics') or {}) if isinstance(result, dict) else {}
        errors = metrics.get('errors') if isinstance(metrics, dict) else {}
        row.status = status
        row.finished_at = now
        row.duration_seconds = max((now - row.started_at).total_seconds(), 0)
        row.requests = int(metrics.get('requests') or result.get('requests') or 0) if isinstance(result, dict) else 0
        row.rps = metrics.get('rps') if isinstance(metrics, dict) else None
        latency = metrics.get('latency') if isinstance(metrics, dict) else {}
        row.latency_avg_ms = latency.get('avg_ms') if isinstance(latency, dict) else None
        row.latency_p95_ms = latency.get('p95_ms') if isinstance(latency, dict) else None
        row.error_count = sum(int(value or 0) for value in errors.values()) if isinstance(errors, dict) else int(result.get('failed') or 0)
        row.result_json = json.dumps(result or {}, ensure_ascii=False)
