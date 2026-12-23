"""Django-free HTTP executor for interface cases."""
from __future__ import annotations

import json
import threading
from datetime import datetime

from sqlalchemy import select

from app.common.httpx_client import request as http_request

from app.auto_api.assertions_native import (
    apply_extracts,
    evaluate,
    from_legacy,
    normalize_extracts,
    row_to_item,
)
from app.auto_api.json_util import dumps_json, parse_maybe_json
from app.auto_api.template import RenderError, render_value
from app.models.native import AutoApiAssertion, AutoApiInfo, AutoApiRun, AutoApiStep
from app.native_db import SessionLocal

_stop_flags = set()
_lock = threading.Lock()


def request_stop(run_id):
    with _lock:
        _stop_flags.add(int(run_id))


def _stopped(run_id):
    with _lock:
        return int(run_id) in _stop_flags


def _clear_stop(run_id):
    with _lock:
        _stop_flags.discard(int(run_id))


def _case_steps(db, case):
    steps = db.scalars(
        select(AutoApiStep).where(AutoApiStep.case_id == case.id).order_by(AutoApiStep.seq, AutoApiStep.id)
    ).all()
    if steps:
        return steps
    return [None]


def _step_assertions(db, case, step):
    if step is not None:
        rows = db.scalars(
            select(AutoApiAssertion)
            .where(AutoApiAssertion.step_id == step.id)
            .order_by(AutoApiAssertion.seq, AutoApiAssertion.id)
        ).all()
        if rows:
            return [row_to_item(row) for row in rows]
    return from_legacy(case.assertion, case.assertion_data)


def _render_text(value, variables):
    if value is None:
        return ''
    if not isinstance(value, str):
        return render_value(value, variables)
    if not value:
        return value
    stripped = value.lstrip()
    if stripped.startswith('{') or stripped.startswith('['):
        parsed = parse_maybe_json(value, default='')
        if isinstance(parsed, (dict, list)):
            return render_value(parsed, variables)
    return render_value(value, variables)


def execute_case(case_id, stop_on_fail=None):
    with SessionLocal() as db:
        case = db.get(AutoApiInfo, case_id)
        if case is None:
            return 'Failed', {'message': 'Case not found'}
        steps = _case_steps(db, case)
        fail_fast = case.stop_on_fail if stop_on_fail is None else bool(stop_on_fail)
        case_snapshot = {
            'id': case.id,
            'name': case.name,
            'host': case.host,
            'uri': case.uri,
            'method': case.method,
            'headers': case.headers,
            'query': case.query,
            'body': case.body,
            'assertion': case.assertion,
            'assertion_data': case.assertion_data,
            'stop_on_fail': fail_fast,
        }
        step_payloads = []
        for step in steps:
            if step is None:
                step_payloads.append({
                    'id': None,
                    'seq': 1,
                    'name': '',
                    'host': case.host,
                    'uri': case.uri,
                    'method': case.method,
                    'headers': case.headers,
                    'query': case.query,
                    'body': case.body,
                    'extracts': '[]',
                    'assertions': from_legacy(case.assertion, case.assertion_data),
                })
            else:
                step_payloads.append({
                    'id': step.id,
                    'seq': step.seq,
                    'name': step.name,
                    'host': step.host or case.host,
                    'uri': step.uri or case.uri,
                    'method': step.method or case.method,
                    'headers': step.headers,
                    'query': step.query,
                    'body': step.body,
                    'extracts': step.extracts,
                    'assertions': _step_assertions(db, case, step),
                })

    variables = {}
    reports = []
    for step in step_payloads:
        report = {
            'seq': step['seq'],
            'name': step.get('name') or '',
            'passed': False,
            'skipped': False,
            'status_code': None,
            'failed_step': None,
            'failed_type': None,
            'message': None,
            'extracts': {},
            'assertions': [],
        }
        try:
            host = str(_render_text(step['host'] or case_snapshot['host'], variables) or '')
            uri = str(_render_text(step['uri'] or case_snapshot['uri'], variables) or '')
            method = str(_render_text(step['method'] or 'GET', variables) or 'GET')
            headers = _render_text(step['headers'] or '{}', variables)
            query = _render_text(step['query'] or '{}', variables)
            body = _render_text(step['body'] or '', variables)
            if isinstance(headers, str):
                headers = parse_maybe_json(headers, {})
            headers = dict(headers or {})
            headers.setdefault('X-Test-Platform-Source', 'automation')
            if isinstance(query, str):
                query = parse_maybe_json(query, {})
        except RenderError as exc:
            report['failed_step'] = 0
            report['failed_type'] = 'render'
            report['message'] = str(exc)
            reports.append(report)
            if fail_fast:
                break
            continue
        url = host.rstrip('/') + uri
        request_kwargs = {'headers': headers or {}, 'params': query or {}, 'timeout': 30}
        if isinstance(body, (dict, list)):
            request_kwargs['json'] = body
        else:
            request_kwargs['content'] = body or ''
        try:
            response = http_request(method, url, **request_kwargs)
        except Exception as exc:
            report['failed_step'] = 0
            report['failed_type'] = 'http'
            report['message'] = str(exc)
            reports.append(report)
            if fail_fast:
                break
            continue
        try:
            payload = response.json()
        except Exception:
            payload = response.text
        passed, details, assertion_failed = evaluate(
            step['assertions'],
            response.status_code,
            payload,
            stop_on_fail=fail_fast,
            variables=variables,
        )
        extracts = normalize_extracts(step.get('extracts'))
        extracted, extract_errors = apply_extracts(extracts, payload)
        variables.update(extracted)
        report['status_code'] = response.status_code
        report['assertions'] = details
        report['extracts'] = extracted
        report['failed_step'] = assertion_failed
        if not passed:
            failed = next((item for item in details if item.get('seq') == assertion_failed), None)
            report['failed_type'] = (failed or {}).get('type')
            report['message'] = (failed or {}).get('message') or f'step {assertion_failed} failed'
        if extract_errors:
            if passed:
                report['failed_step'] = 0
                report['failed_type'] = 'extract'
                report['message'] = extract_errors[0]
            passed = False
        report['passed'] = passed
        reports.append(report)
        _write_assertion_results(details)
        if not passed and fail_fast:
            break

    summary = _build_report(reports, fail_fast)
    status = 'PASS' if reports and all(item.get('passed') for item in reports) else 'Failed'
    summary['status'] = status
    with SessionLocal.begin() as db:
        case = db.get(AutoApiInfo, case_id)
        if case is not None:
            case.status = status
            case.last_response = dumps_json(summary)
            case.updated_time = datetime.utcnow()
    return status, summary


def _build_report(step_reports, stop_on_fail):
    chain = len(step_reports) > 1
    first_fail = next((item for item in step_reports if not item.get('passed')), None)
    first = step_reports[0] if step_reports else {}
    report = {
        'kind': 'chain' if chain else 'single',
        'stop_on_fail': stop_on_fail,
        'steps': step_reports,
        'status_code': first.get('status_code'),
        'assertions': first.get('assertions') or [],
    }
    if first_fail is None:
        report['failed_step'] = None
        report['failed_type'] = None
        report['message'] = None
        return report
    if chain:
        report['failed_step'] = first_fail.get('seq')
        report['failed_type'] = first_fail.get('failed_type')
        report['message'] = first_fail.get('message') or f'step {first_fail.get("seq")} failed'
        return report
    report['status_code'] = first_fail.get('status_code')
    report['failed_step'] = first_fail.get('failed_step')
    report['failed_type'] = first_fail.get('failed_type')
    report['message'] = first_fail.get('message')
    report['assertions'] = first_fail.get('assertions') or []
    return report


def _write_assertion_results(details):
    with SessionLocal.begin() as db:
        for item in details or []:
            assertion_id = item.get('id')
            if not assertion_id:
                continue
            row = db.get(AutoApiAssertion, assertion_id)
            if row is None:
                continue
            row.last_passed = bool(item.get('passed'))
            row.last_actual = dumps_json(item.get('actual')) if not isinstance(item.get('actual'), str) else item.get('actual')
            row.last_message = (item.get('message') or '')[:500]
            row.updated_time = datetime.utcnow()


def execute_run(run_id, case_id, user=None, stop_on_fail=None):
    try:
        if _stopped(run_id):
            status, summary = 'Failed', {'status': 'Failed', 'message': 'stopped'}
        else:
            with SessionLocal.begin() as db:
                case = db.get(AutoApiInfo, case_id)
                if case is not None:
                    case.status = 'running'
            status, summary = execute_case(case_id, stop_on_fail=stop_on_fail)
        with SessionLocal.begin() as db:
            run = db.get(AutoApiRun, run_id)
            if run is not None:
                run.status = 'finished' if status in ('PASS', 'Failed') else status
                run.summary = dumps_json(summary)
                run.finished_at = datetime.utcnow()
    finally:
        _clear_stop(run_id)


def execute_group(run_id, group, team_id=None, stop_on_fail=None):
    summary = []
    try:
        with SessionLocal() as db:
            query = select(AutoApiInfo).where(AutoApiInfo.group == group).order_by(AutoApiInfo.create_time, AutoApiInfo.id)
            if team_id is not None:
                query = query.where(AutoApiInfo.team_id == team_id)
            cases = db.scalars(query).all()
            case_ids = [(case.id, case.name) for case in cases]
        for case_id, name in case_ids:
            if _stopped(run_id):
                summary.append({'name': name, 'status': 'Failed', 'detail': {'message': 'stopped'}})
                break
            status, detail = execute_case(case_id, stop_on_fail=stop_on_fail)
            summary.append({'name': name, 'status': status, 'detail': detail})
        with SessionLocal.begin() as db:
            run = db.get(AutoApiRun, run_id)
            if run is not None:
                run.status = 'finished'
                run.summary = dumps_json(summary)
                run.finished_at = datetime.utcnow()
    except Exception as exc:
        with SessionLocal.begin() as db:
            run = db.get(AutoApiRun, run_id)
            if run is not None:
                run.status = 'failed'
                run.summary = dumps_json({'message': str(exc), 'group': group})
                run.finished_at = datetime.utcnow()
    finally:
        _clear_stop(run_id)


def run_scheduled_group(group, team_id=None, created_by='', stop_on_fail=None):
    with SessionLocal.begin() as db:
        run = AutoApiRun(
            team_id=team_id,
            case_name='',
            group=group,
            trigger='schedule',
            status='running',
            summary='',
            created_by=created_by or '',
        )
        db.add(run)
        db.flush()
        run_id = run.id
    execute_group(run_id, group, team_id, stop_on_fail=stop_on_fail)


def start_execution(run_id, case_id, user=None, stop_on_fail=None):
    threading.Thread(
        target=execute_run,
        args=(run_id, case_id, user, stop_on_fail),
        daemon=True,
    ).start()


def start_group_execution(run_id, group, team_id=None, stop_on_fail=None):
    threading.Thread(
        target=execute_group,
        args=(run_id, group, team_id, stop_on_fail),
        daemon=True,
    ).start()
