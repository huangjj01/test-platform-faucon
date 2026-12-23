"""Native FastAPI endpoints for the interface-case lifecycle."""
from __future__ import annotations

import json
from datetime import datetime

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select

from app.auto_api.assertions_native import item_spec, normalize_assertions, normalize_extracts, sync_legacy_fields
from app.auto_api.json_util import parse_maybe_json
from app.auto_executor_native import request_stop, start_execution, start_group_execution
from app.config import settings
from app.models.native import (
    AutoApiAssertion,
    AutoApiExecuteRequest,
    AutoApiInfo,
    AutoApiRun,
    AutoApiStep,
    AuthUser,
    Team,
)
from app.native_auth import current_user
from app.native_db import SessionLocal
from app.native_token import (
    SCOPE_CASE_DELETE,
    SCOPE_CASE_EXECUTE,
    SCOPE_CASE_READ,
    SCOPE_CASE_WRITE,
    token_has_scope,
)

router = APIRouter(prefix='/api', tags=['auto_api'])


def _team(user):
    if user.get('role') == 'admin':
        return None
    return user.get('team_id')


def _require_scope(request: Request, scope):
    token = getattr(request.state, 'api_token', None)
    if not token_has_scope(token, scope):
        raise HTTPException(403, f'Missing scope: {scope}')


def _as_text(value):
    if value is None:
        return ''
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def _as_bool(value, default=None):
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ('1', 'true', 'yes')


def _serialize_step(db, step):
    assertions = db.scalars(
        select(AutoApiAssertion).where(AutoApiAssertion.step_id == step.id).order_by(AutoApiAssertion.seq)
    ).all()
    return {
        'id': step.id,
        'seq': step.seq,
        'name': step.name,
        'host': step.host,
        'uri': step.uri,
        'method': step.method,
        'headers': step.headers,
        'query': step.query,
        'body': step.body,
        'extracts': parse_maybe_json(step.extracts, []),
        'assertions': [item_row(row) for row in assertions],
    }


def item_row(row):
    from app.auto_api.assertions_native import row_to_item
    item = row_to_item(row)
    item['last_passed'] = row.last_passed
    item['last_actual'] = row.last_actual
    item['last_message'] = row.last_message
    return item


def _serialize_case(db, case):
    steps = db.scalars(
        select(AutoApiStep).where(AutoApiStep.case_id == case.id).order_by(AutoApiStep.seq, AutoApiStep.id)
    ).all()
    serialized_steps = [_serialize_step(db, step) for step in steps]
    data = {
        'id': case.id,
        'team_id': case.team_id,
        'name': case.name,
        'group': case.group,
        'host': case.host,
        'uri': case.uri,
        'method': case.method,
        'headers': case.headers,
        'query': case.query,
        'body': case.body,
        'assertion': case.assertion,
        'assertion_data': case.assertion_data,
        'assertions': serialized_steps[0]['assertions'] if serialized_steps else normalize_assertions(
            case.assertions, case.assertion, case.assertion_data
        ),
        'stop_on_fail': case.stop_on_fail,
        'status': case.status,
        'last_response': case.last_response,
        'create_time': case.create_time.isoformat() if case.create_time else None,
        'updated_time': case.updated_time.isoformat() if case.updated_time else None,
        'steps': serialized_steps,
        'step_count': len(serialized_steps) or 1,
        'kind': 'chain' if len(serialized_steps) > 1 else 'single',
    }
    if serialized_steps:
        data['host'] = serialized_steps[0].get('host') or data['host']
        data['uri'] = serialized_steps[0].get('uri') or data['uri']
        data['method'] = serialized_steps[0].get('method') or data['method']
    return data


def _visible_case(db, user, case_id=None, name=None):
    query = select(AutoApiInfo)
    if case_id is not None:
        query = query.where(AutoApiInfo.id == case_id)
    if name is not None:
        query = query.where(AutoApiInfo.name == name)
    team_id = _team(user)
    if team_id is not None:
        query = query.where(AutoApiInfo.team_id == team_id)
    return db.scalar(query)


def _resolve_write_team(db, user, data):
    if user.get('role') == 'admin':
        team_id = data.get('team_id') or user.get('team_id')
        if team_id:
            return int(team_id)
        team = db.scalar(select(Team).order_by(Team.id).limit(1))
        if team is None:
            raise HTTPException(422, 'No team configured')
        return team.id
    if not user.get('team_id'):
        raise HTTPException(403, 'User profile not configured.')
    return user['team_id']


def _replace_steps(db, case, steps):
    old_steps = db.scalars(select(AutoApiStep).where(AutoApiStep.case_id == case.id)).all()
    for step in old_steps:
        db.delete(step)
    db.flush()
    for seq, spec in enumerate(steps, 1):
        assertions = normalize_assertions(spec.get('assertions'), spec.get('assertion', case.assertion), spec.get('assertion_data'))
        step = AutoApiStep(
            case_id=case.id,
            seq=seq,
            name=spec.get('name') or '',
            host=spec.get('host') or case.host,
            uri=spec.get('uri') or case.uri,
            method=spec.get('method') or case.method or 'GET',
            headers=_as_text(spec.get('headers')),
            query=_as_text(spec.get('query')),
            body=_as_text(spec.get('body')),
            extracts=json.dumps(normalize_extracts(spec.get('extracts')), ensure_ascii=False),
        )
        db.add(step)
        db.flush()
        for assertion_seq, item in enumerate(assertions, 1):
            db.add(AutoApiAssertion(
                case_id=case.id,
                step_id=step.id,
                seq=assertion_seq,
                type=(item.get('type') or 'status'),
                spec=json.dumps(item_spec(item), ensure_ascii=False),
            ))


@router.get('/getApiCaseList')
def list_cases(
    request: Request,
    user=Depends(current_user),
    group: Optional[str] = None,
    team_id: Optional[int] = None,
    page: int = Query(1, ge=1),
    size: int = Query(10, ge=1, le=200),
):
    _require_scope(request, SCOPE_CASE_READ)
    if user.get('role') not in ('admin', 'tester', 'developer'):
        raise HTTPException(403, 'Permission denied.')
    with SessionLocal() as db:
        query = select(AutoApiInfo)
        count_query = select(func.count()).select_from(AutoApiInfo)
        visible_team = _team(user)
        if visible_team is not None:
            query = query.where(AutoApiInfo.team_id == visible_team)
            count_query = count_query.where(AutoApiInfo.team_id == visible_team)
        elif team_id:
            query = query.where(AutoApiInfo.team_id == team_id)
            count_query = count_query.where(AutoApiInfo.team_id == team_id)
        if group:
            query = query.where(AutoApiInfo.group == group)
            count_query = count_query.where(AutoApiInfo.group == group)
        total = db.scalar(count_query) or 0
        rows = db.scalars(
            query.order_by(AutoApiInfo.group.desc(), AutoApiInfo.create_time.desc())
            .offset((page - 1) * size)
            .limit(size)
        ).all()
        data = [_serialize_case(db, row) for row in rows]
    return {'code': 200, 'message': 'success', 'totalAccount': total, 'data': data}


@router.post('/addApiCase')
def add_case(payload: dict, request: Request, user=Depends(current_user)):
    _require_scope(request, SCOPE_CASE_WRITE)
    if user.get('role') not in ('admin', 'tester'):
        raise HTTPException(403, 'Permission denied.')
    name = (payload.get('name') or '').strip()
    if not name:
        raise HTTPException(400, 'Invalid request body.')
    with SessionLocal.begin() as db:
        team_id = _resolve_write_team(db, user, payload)
        case = db.scalar(select(AutoApiInfo).where(AutoApiInfo.team_id == team_id, AutoApiInfo.name == name))
        raw_steps = payload.get('steps')
        if isinstance(raw_steps, list) and raw_steps:
            steps = [step for step in raw_steps if isinstance(step, dict)]
        else:
            steps = [{
                'name': '',
                'host': payload.get('host', ''),
                'uri': payload.get('uri', ''),
                'method': payload.get('method') or 'GET',
                'headers': payload.get('headers', ''),
                'query': payload.get('query', ''),
                'body': payload.get('body', ''),
                'extracts': payload.get('extracts') or [],
                'assertions': payload.get('assertions'),
                'assertion': payload.get('assertion', 200),
                'assertion_data': payload.get('assertion_data'),
            }]
        first = steps[0]
        assertions = normalize_assertions(first.get('assertions'), first.get('assertion', payload.get('assertion', 200)), first.get('assertion_data', payload.get('assertion_data')))
        status_expect, assertion_data = sync_legacy_fields(assertions)
        values = {
            'group': payload.get('group', ''),
            'host': first.get('host', payload.get('host', '')),
            'uri': first.get('uri', payload.get('uri', '')),
            'method': first.get('method') or payload.get('method') or 'GET',
            'headers': _as_text(first.get('headers', payload.get('headers', ''))),
            'query': _as_text(first.get('query', payload.get('query', ''))),
            'body': _as_text(first.get('body', payload.get('body', ''))),
            'assertion': status_expect,
            'assertion_data': assertion_data,
            'assertions': json.dumps(assertions, ensure_ascii=False),
            'stop_on_fail': _as_bool(payload.get('stop_on_fail'), False),
        }
        if case is None:
            case = AutoApiInfo(team_id=team_id, name=name, status='init', last_response='', **values)
            db.add(case)
            db.flush()
        else:
            for key, value in values.items():
                setattr(case, key, value)
            case.updated_time = datetime.utcnow()
        _replace_steps(db, case, steps)
        return {'code': 200, 'message': 'success', 'data': {'id': case.id, 'name': case.name}}


@router.post('/delApiCase')
def delete_case(body: dict, request: Request, user=Depends(current_user)):
    _require_scope(request, SCOPE_CASE_DELETE)
    if user.get('role') not in ('admin', 'tester'):
        raise HTTPException(403, 'Permission denied.')
    with SessionLocal.begin() as db:
        case = _visible_case(db, user, case_id=body.get('id'), name=body.get('name'))
        if case is None:
            raise HTTPException(404, 'Case not found.')
        db.delete(case)
    return {'code': 200, 'message': 'success'}


def _create_run(db, team_id, case_name, group, trigger, created_by):
    run = AutoApiRun(
        team_id=team_id,
        case_name=case_name or '',
        group=group or '',
        trigger=trigger,
        status='running',
        summary='',
        created_by=created_by or '',
    )
    db.add(run)
    db.flush()
    return run


@router.post('/singleInterfaceTest')
def execute_case(body: dict, request: Request, user=Depends(current_user)):
    _require_scope(request, SCOPE_CASE_EXECUTE)
    if user.get('role') not in ('admin', 'tester'):
        raise HTTPException(403, '请使用申请执行，由测试 Owner 审批后执行')
    with SessionLocal.begin() as db:
        case = _visible_case(db, user, case_id=body.get('id') or body.get('case_id'), name=body.get('name'))
        if case is None:
            raise HTTPException(404, 'Case not found.')
        run = _create_run(db, case.team_id, case.name, '', 'single', user.get('username'))
        case.status = 'running'
        run_id, case_id = run.id, case.id
    start_execution(run_id, case_id, user, stop_on_fail=_as_bool(body.get('stop_on_fail'), None))
    return {'code': 200, 'message': 'success', 'data': {'run_id': run_id, 'status': 'running'}}


@router.post('/exeTesting')
def execute_group_api(body: dict, request: Request, user=Depends(current_user)):
    _require_scope(request, SCOPE_CASE_EXECUTE)
    if user.get('role') not in ('admin', 'tester'):
        raise HTTPException(403, '请使用申请执行，由测试 Owner 审批后执行')
    group = body.get('group')
    if not group:
        raise HTTPException(400, 'Invalid request body.')
    team_id = body.get('team_id') if user.get('role') == 'admin' else user.get('team_id')
    stop_on_fail = _as_bool(body.get('stop_on_fail'), None)
    schedule_time = body.get('schedule_time')
    schedule_unit = body.get('schedule_unit')
    if schedule_time and schedule_unit:
        if not settings.enable_schedulers:
            raise HTTPException(503, 'Scheduler disabled on this instance')
        from app.auto_api.scheduler_native import add_interval_job, interval_seconds, schedule_job_id
        from app.auto_executor_native import run_scheduled_group
        seconds = interval_seconds(schedule_unit, schedule_time)
        if seconds is None:
            raise HTTPException(400, '不支持的时间单位')
        try:
            add_interval_job(
                schedule_job_id(team_id, group),
                run_scheduled_group,
                seconds,
                [group, team_id, user.get('username'), stop_on_fail],
            )
        except RuntimeError as exc:
            raise HTTPException(400, str(exc))
    with SessionLocal.begin() as db:
        run = _create_run(
            db,
            team_id,
            '',
            group,
            'schedule' if schedule_time and schedule_unit else 'manual',
            user.get('username'),
        )
        run_id = run.id
    start_group_execution(run_id, group, team_id, stop_on_fail=stop_on_fail)
    return {'code': 200, 'message': 'success', 'data': {'run_id': run_id}}


@router.post('/stopTesting')
def stop_testing(body: dict, request: Request, user=Depends(current_user)):
    _require_scope(request, SCOPE_CASE_EXECUTE)
    if user.get('role') not in ('admin', 'tester'):
        raise HTTPException(403, '请使用申请执行，由测试 Owner 审批后执行')
    group = body.get('group')
    if not group:
        raise HTTPException(400, 'group is required.')
    team_id = body.get('team_id') if user.get('role') == 'admin' else user.get('team_id')
    from app.auto_api.scheduler_native import remove_job, schedule_job_id
    from app.auto_executor_native import request_stop
    with SessionLocal() as db:
        running = db.scalars(
            select(AutoApiRun).where(AutoApiRun.group == group, AutoApiRun.status == 'running')
        ).all()
        for run in running:
            if team_id is None or run.team_id == team_id:
                request_stop(run.id)
    if settings.enable_schedulers:
        try:
            remove_job(schedule_job_id(team_id, group))
        except RuntimeError:
            pass
    return {'code': 200, 'message': 'success'}


@router.get('/autoApi/run/{run_id}')
def get_run(run_id: int, request: Request, user=Depends(current_user)):
    _require_scope(request, SCOPE_CASE_READ)
    with SessionLocal() as db:
        run = db.get(AutoApiRun, run_id)
        if run is None:
            raise HTTPException(404, 'Run not found.')
        if _team(user) is not None and run.team_id != _team(user):
            raise HTTPException(404, 'Run not found.')
        summary = parse_maybe_json(run.summary, None)
        if summary is None and run.summary:
            summary = run.summary
        result_status = None
        if isinstance(summary, dict):
            result_status = summary.get('status')
        elif isinstance(summary, list) and summary:
            result_status = 'Failed' if any(item.get('status') == 'Failed' for item in summary) else 'PASS'
        data = {
            'id': run.id,
            'team_id': run.team_id,
            'case_name': run.case_name,
            'group': run.group,
            'trigger': run.trigger,
            'status': run.status,
            'result_status': result_status,
            'summary': summary,
            'started_at': run.started_at.isoformat() if run.started_at else None,
            'finished_at': run.finished_at.isoformat() if run.finished_at else None,
            'created_by': run.created_by,
        }
    return {'code': 200, 'message': 'success', 'data': data}


def _serialize_request(db, row):
    applicant = db.get(AuthUser, row.applicant_id)
    reviewer = db.get(AuthUser, row.reviewer_id) if row.reviewer_id else None
    return {
        'id': row.id,
        'request_type': row.request_type,
        'case_name': row.case_name,
        'group': row.group,
        'stop_on_fail': row.stop_on_fail,
        'remark': row.remark,
        'status': row.status,
        'applicant': applicant.username if applicant else '',
        'reviewer': reviewer.username if reviewer else '',
        'review_message': row.review_message,
        'reviewed_at': row.reviewed_at.isoformat() if row.reviewed_at else None,
        'created_at': row.created_at.isoformat() if row.created_at else None,
        'run_id': row.run_id,
        'team_id': row.team_id,
    }


@router.post('/autoApi/executeRequest')
def request_execution(body: dict, request: Request, user=Depends(current_user)):
    if user.get('role') in ('tester', 'admin'):
        return execute_case(body, request, user)
    if user.get('role') != 'developer':
        raise HTTPException(403, 'Permission denied.')
    if not user.get('team_id'):
        raise HTTPException(403, 'User profile not configured.')
    request_type = body.get('type') or 'single'
    with SessionLocal.begin() as db:
        pending = select(AutoApiExecuteRequest).where(
            AutoApiExecuteRequest.team_id == user['team_id'],
            AutoApiExecuteRequest.status == 'pending',
            AutoApiExecuteRequest.request_type == request_type,
        )
        if request_type == 'single':
            case_name = body.get('name') or body.get('case_name')
            if not case_name:
                raise HTTPException(400, 'name is required.')
            case = _visible_case(db, user, name=case_name)
            if case is None:
                raise HTTPException(404, 'Case not found.')
            pending = pending.where(AutoApiExecuteRequest.case_name == case_name)
            if db.scalar(pending):
                raise HTTPException(403, '已有待审批的执行申请')
            row = AutoApiExecuteRequest(
                team_id=user['team_id'],
                request_type='single',
                case_name=case_name,
                group='',
                stop_on_fail=_as_bool(body.get('stop_on_fail'), None),
                remark=(body.get('remark') or '')[:500],
                status='pending',
                applicant_id=user['id'],
            )
        elif request_type == 'group':
            group = body.get('group')
            if not group:
                raise HTTPException(400, 'group is required.')
            pending = pending.where(AutoApiExecuteRequest.group == group)
            if db.scalar(pending):
                raise HTTPException(403, '已有待审批的执行申请')
            row = AutoApiExecuteRequest(
                team_id=user['team_id'],
                request_type='group',
                case_name='',
                group=group,
                stop_on_fail=_as_bool(body.get('stop_on_fail'), None),
                remark=(body.get('remark') or '')[:500],
                status='pending',
                applicant_id=user['id'],
            )
        else:
            raise HTTPException(400, 'Invalid request type.')
        db.add(row)
        db.flush()
        data = _serialize_request(db, row)
    return {'code': 200, 'message': 'success', 'data': data}


@router.get('/autoApi/executeRequests')
def list_requests(request: Request, user=Depends(current_user), scope: str = 'mine'):
    with SessionLocal() as db:
        query = select(AutoApiExecuteRequest)
        if user.get('role') == 'admin':
            if scope == 'pending':
                query = query.where(AutoApiExecuteRequest.status == 'pending')
            else:
                query = query.where(AutoApiExecuteRequest.applicant_id == user['id'])
        else:
            if not user.get('team_id'):
                raise HTTPException(403, 'User profile not configured.')
            if scope == 'pending':
                if not user.get('is_team_owner'):
                    raise HTTPException(403, '仅测试 Owner 可审批。')
                query = query.where(
                    AutoApiExecuteRequest.team_id == user['team_id'],
                    AutoApiExecuteRequest.status == 'pending',
                )
            else:
                query = query.where(
                    AutoApiExecuteRequest.applicant_id == user['id'],
                    AutoApiExecuteRequest.team_id == user['team_id'],
                )
        rows = db.scalars(query.order_by(AutoApiExecuteRequest.created_at.desc()).limit(100)).all()
        data = [_serialize_request(db, row) for row in rows]
    return {'code': 200, 'message': 'success', 'data': data, 'totalAccount': len(data)}


@router.post('/autoApi/executeRequest/review')
def review_request(body: dict, user=Depends(current_user)):
    if user.get('role') != 'admin' and not user.get('is_team_owner'):
        raise HTTPException(403, '仅测试 Owner 可审批。')
    request_id = body.get('id')
    action = body.get('action')
    if action is None and 'approved' in body:
        action = 'approve' if body.get('approved') else 'reject'
    with SessionLocal.begin() as db:
        row = db.get(AutoApiExecuteRequest, request_id)
        if row is None or (user.get('role') != 'admin' and row.team_id != user.get('team_id')):
            raise HTTPException(404, 'Request not found')
        if row.status != 'pending':
            raise HTTPException(403, '申请已处理')
        if action not in ('approve', 'reject'):
            raise HTTPException(400, 'Invalid action.')
        row.status = 'approved' if action == 'approve' else 'rejected'
        row.reviewer_id = user['id']
        row.review_message = (body.get('message') or '')[:500]
        row.reviewed_at = datetime.utcnow()
        kind = None
        run_id = None
        case_id = None
        if action == 'approve':
            if row.request_type == 'single':
                case = db.scalar(select(AutoApiInfo).where(
                    AutoApiInfo.team_id == row.team_id,
                    AutoApiInfo.name == row.case_name,
                ))
                if case is None:
                    raise HTTPException(404, 'Case not found.')
                run = _create_run(db, row.team_id, case.name, '', 'approved', user.get('username'))
                row.run_id = run.id
                case_id = case.id
                run_id = run.id
                kind = 'single'
            else:
                run = _create_run(db, row.team_id, '', row.group, 'approved', user.get('username'))
                row.run_id = run.id
                run_id = run.id
                kind = 'group'
                case_id = None
        data = _serialize_request(db, row)
        approved_kind = kind if action == 'approve' else None
        approved_run_id = run_id if action == 'approve' else None
        approved_case_id = case_id if action == 'approve' else None
        approved_stop = row.stop_on_fail
    if action == 'approve':
        if approved_kind == 'single':
            start_execution(approved_run_id, approved_case_id, user, stop_on_fail=approved_stop)
        else:
            start_group_execution(approved_run_id, data['group'], data['team_id'], stop_on_fail=approved_stop)
    return {'code': 200, 'message': 'success', 'data': data}


@router.post('/autoApi/executeRequest/cancel')
def cancel_request(body: dict, user=Depends(current_user)):
    if user.get('role') != 'developer':
        raise HTTPException(403, '开发仅可查看与申请执行。')
    with SessionLocal.begin() as db:
        row = db.get(AutoApiExecuteRequest, body.get('id'))
        if row is None or row.applicant_id != user['id'] or row.status != 'pending':
            raise HTTPException(404, 'Request not found.')
        row.status = 'cancelled'
        row.reviewed_at = datetime.utcnow()
        data = _serialize_request(db, row)
    return {'code': 200, 'message': 'success', 'data': data}


@router.post('/admin/token/create')
def create_token(body: dict, user=Depends(current_user)):
    if user.get('role') != 'admin':
        raise HTTPException(403, 'Only admin can create API tokens.')
    user_id = body.get('user_id')
    name = body.get('name')
    if not user_id or not name:
        raise HTTPException(400, 'Invalid request body.')
    from app.native_token import create_api_token
    raw, payload = create_api_token(user_id, name, body.get('scopes') or [])
    if payload is None:
        raise HTTPException(404, 'User not found.')
    return {'code': 200, 'message': 'success', 'data': payload}


@router.get('/admin/tokens')
def list_tokens(user=Depends(current_user)):
    if user.get('role') != 'admin':
        raise HTTPException(403, 'Only admin can list API tokens.')
    from app.native_token import list_api_tokens
    return {'code': 200, 'message': 'success', 'data': list_api_tokens()}


@router.post('/admin/token/revoke')
def revoke_token(body: dict, user=Depends(current_user)):
    if user.get('role') != 'admin':
        raise HTTPException(403, 'Only admin can revoke API tokens.')
    from app.native_token import revoke_api_token
    if not body.get('id') or not revoke_api_token(body.get('id')):
        raise HTTPException(404, 'Token not found.')
    return {'code': 200, 'message': 'success'}
