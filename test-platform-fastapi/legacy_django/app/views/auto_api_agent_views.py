"""给 Agent / CLI 用的接口：保存前校验、查询某次运行、管理 API Token。

Token 的创建、列表、吊销只允许平台管理员，而且明文只在创建响应里出现一次。
"""

import json

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from app.auth_api_token import create_api_token
from app.auto_api.json_util import parse_maybe_json
from app.auto_api.validate import validate_case_payload
from app.models import ApiToken, AutoApiRun
from app.permissions.auto_api import (
    CaseNotFound,
    PermissionDenied,
    ProfileNotConfigured,
    can_view_cases,
    case_not_found_response,
    get_team_case,
    is_platform_admin,
    permission_denied_response,
    profile_not_configured_response,
    require_profile,
)
from app.permissions.scopes import (
    SCOPE_CASE_READ,
    require_scope,
    scope_denied_response,
    ScopeDenied,
)
from app.views.responses import fail_payload, success_payload


@csrf_exempt
@require_http_methods(['POST'])
def validate_case(request):
    """POST /api/autoApi/validateCase。不落库，只返回 valid 和 errors。"""
    try:
        if not can_view_cases(request.user):
            return permission_denied_response()
        require_scope(request, SCOPE_CASE_READ)
        data = json.loads(request.body)
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    except (json.JSONDecodeError, TypeError):
        return JsonResponse({**fail_payload(), 'message': 'Invalid request body.'}, status=400)

    errors = validate_case_payload(data)
    payload = success_payload()
    payload['data'] = {'valid': not errors, 'errors': errors}
    return JsonResponse(payload)


@require_http_methods(['GET'])
def get_run(request, run_id):
    """GET /api/autoApi/run/<id>。其它团队的运行记录按「找不到」返回，不区分无权和没有。"""
    try:
        if not can_view_cases(request.user):
            return permission_denied_response()
        require_scope(request, SCOPE_CASE_READ)
        run = AutoApiRun.objects.get(id=run_id)
        _ensure_run_visible(request.user, run)
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    except AutoApiRun.DoesNotExist:
        return JsonResponse({**fail_payload(), 'message': 'Run not found.'}, status=404)
    except CaseNotFound:
        return case_not_found_response()

    payload = success_payload()
    payload['data'] = _serialize_run(run)
    return JsonResponse(payload)


@csrf_exempt
@require_http_methods(['POST'])
def create_token(request):
    if not is_platform_admin(request.user):
        return permission_denied_response('Only admin can create API tokens.')
    try:
        data = json.loads(request.body)
        user_id = data['user_id']
        name = data['name']
        scopes = data.get('scopes') or []
    except (json.JSONDecodeError, KeyError, TypeError):
        return JsonResponse({**fail_payload(), 'message': 'Invalid request body.'}, status=400)

    from django.contrib.auth.models import User
    try:
        user = User.objects.get(id=user_id)
    except User.DoesNotExist:
        return JsonResponse({**fail_payload(), 'message': 'User not found.'}, status=404)

    raw, row = create_api_token(user, name, scopes)
    payload = success_payload()
    payload['data'] = {
        'id': row.id,
        'name': row.name,
        'token': raw,
        'token_prefix': row.token_prefix,
        'scopes': row.scope_list(),
        'user_id': user.id,
        'username': user.get_username(),
    }
    return JsonResponse(payload)


@require_http_methods(['GET'])
def list_tokens(request):
    if not is_platform_admin(request.user):
        return permission_denied_response('Only admin can list API tokens.')
    rows = ApiToken.objects.select_related('user').order_by('-created_at')[:200]
    payload = success_payload()
    payload['data'] = [{
        'id': row.id,
        'name': row.name,
        'token_prefix': row.token_prefix,
        'scopes': row.scope_list(),
        'is_active': row.is_active,
        'user_id': row.user_id,
        'username': row.user.get_username(),
        'last_used_at': row.last_used_at.isoformat() if row.last_used_at else None,
        'created_at': row.created_at.isoformat() if row.created_at else None,
    } for row in rows]
    return JsonResponse(payload)


@csrf_exempt
@require_http_methods(['POST'])
def revoke_token(request):
    if not is_platform_admin(request.user):
        return permission_denied_response('Only admin can revoke API tokens.')
    try:
        data = json.loads(request.body)
        token_id = data['id']
    except (json.JSONDecodeError, KeyError, TypeError):
        return JsonResponse({**fail_payload(), 'message': 'Invalid request body.'}, status=400)
    updated = ApiToken.objects.filter(id=token_id).update(is_active=False)
    if not updated:
        return JsonResponse({**fail_payload(), 'message': 'Token not found.'}, status=404)
    return JsonResponse(success_payload())


def _ensure_run_visible(user, run):
    if is_platform_admin(user):
        return
    profile = require_profile(user)
    if run.team_id is not None and run.team_id != profile.team_id:
        raise CaseNotFound(run.case_name or str(run.id))
    if run.case_name:
        get_team_case(user, run.case_name)


def _serialize_run(run):
    """status 是调度状态；result_status 从 summary 里归纳断言结论（PASS / Failed）。"""
    summary = parse_maybe_json(run.summary, None)
    if summary is None and run.summary:
        summary = run.summary
    result_status = None
    if isinstance(summary, dict):
        result_status = summary.get('status')
        if result_status is None and summary.get('detail'):
            result_status = 'Failed' if summary.get('failed_step') else 'PASS'
    elif isinstance(summary, list) and summary:
        result_status = 'Failed' if any(item.get('status') == 'Failed' for item in summary) else 'PASS'
    return {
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
