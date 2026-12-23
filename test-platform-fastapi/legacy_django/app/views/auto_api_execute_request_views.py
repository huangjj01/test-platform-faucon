"""开发申请执行、测试 Owner 审批。

状态只能从 pending 出发：approve 通过后异步执行并回写 run；
reject 只改状态；cancel 只能由申请人撤销仍在 pending 的申请。
同一团队、同一用例或同一分组不允许两条 pending 并存。
"""

import json
import logging
import threading

from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from app.auto_api.runner import CaseRunner
from app.models import AutoApiExecuteRequest
from app.permissions.auto_api import (
    CaseNotFound,
    PermissionDenied,
    ProfileNotConfigured,
    can_review_execute_request,
    can_submit_execute_request,
    case_not_found_response,
    get_team_case,
    is_platform_admin,
    permission_denied_response,
    profile_not_configured_response,
    require_profile,
)
from app.views.responses import fail_payload, success_payload

logger = logging.getLogger(__name__)


def _serialize_request(row):
    return {
        'id': row.id,
        'request_type': row.request_type,
        'case_name': row.case_name,
        'group': row.group,
        'stop_on_fail': row.stop_on_fail,
        'remark': row.remark,
        'status': row.status,
        'applicant': row.applicant.get_username(),
        'reviewer': row.reviewer.get_username() if row.reviewer_id else '',
        'review_message': row.review_message,
        'reviewed_at': row.reviewed_at.isoformat() if row.reviewed_at else None,
        'created_at': row.created_at.isoformat() if row.created_at else None,
    }


def _pending_exists(team_id, request_type, case_name='', group=''):
    qs = AutoApiExecuteRequest.objects.filter(
        team_id=team_id,
        status=AutoApiExecuteRequest.STATUS_PENDING,
        request_type=request_type,
    )
    if request_type == AutoApiExecuteRequest.TYPE_SINGLE:
        qs = qs.filter(case_name=case_name)
    else:
        qs = qs.filter(group=group)
    return qs.exists()


@csrf_exempt
@require_http_methods(['POST'])
def submit_execute_request(request):
    """POST /api/autoApi/executeRequest。body.type 为 single 或 group。"""
    try:
        if not can_submit_execute_request(request.user):
            return permission_denied_response('开发仅可查看与申请执行。')
        profile = require_profile(request.user)
        data = json.loads(request.body)
        request_type = data['type']
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except (json.JSONDecodeError, KeyError, TypeError):
        return JsonResponse({**fail_payload(), 'message': 'Invalid request body.'}, status=400)

    stop_on_fail = _as_bool(data.get('stop_on_fail'), None)
    remark = (data.get('remark') or '')[:500]

    if request_type == AutoApiExecuteRequest.TYPE_SINGLE:
        case_name = data.get('name') or data.get('case_name')
        if not case_name:
            return JsonResponse({**fail_payload(), 'message': 'name is required.'}, status=400)
        try:
            get_team_case(request.user, case_name)
        except CaseNotFound:
            return case_not_found_response()
        if _pending_exists(profile.team_id, request_type, case_name=case_name):
            return permission_denied_response('已有待审批的执行申请')
        row = AutoApiExecuteRequest.objects.create(
            team=profile.team,
            request_type=request_type,
            case_name=case_name,
            stop_on_fail=stop_on_fail,
            remark=remark,
            applicant=request.user,
        )
    elif request_type == AutoApiExecuteRequest.TYPE_GROUP:
        group = data.get('group')
        if not group:
            return JsonResponse({**fail_payload(), 'message': 'group is required.'}, status=400)
        if _pending_exists(profile.team_id, request_type, group=group):
            return permission_denied_response('已有待审批的执行申请')
        row = AutoApiExecuteRequest.objects.create(
            team=profile.team,
            request_type=request_type,
            group=group,
            stop_on_fail=stop_on_fail,
            remark=remark,
            applicant=request.user,
        )
    else:
        return JsonResponse({**fail_payload(), 'message': 'Invalid request type.'}, status=400)

    payload = success_payload()
    payload['data'] = _serialize_request(row)
    return JsonResponse(payload)


@require_http_methods(['GET'])
def list_execute_requests(request):
    """GET /api/autoApi/executeRequests。

    scope=mine（默认）只看自己提交的；scope=pending 是审批人的待办，
    非 Owner 会 403。最多返回 100 条。
    """
    scope = request.GET.get('scope', 'mine')
    if is_platform_admin(request.user):
        if scope == 'pending':
            qs = AutoApiExecuteRequest.objects.filter(
                status=AutoApiExecuteRequest.STATUS_PENDING,
            )
        else:
            qs = AutoApiExecuteRequest.objects.filter(applicant=request.user)
    else:
        try:
            profile = require_profile(request.user)
        except ProfileNotConfigured:
            return profile_not_configured_response()
        if scope == 'pending':
            if not can_review_execute_request(request.user):
                return permission_denied_response('仅测试 Owner 可审批。')
            qs = AutoApiExecuteRequest.objects.filter(
                team_id=profile.team_id,
                status=AutoApiExecuteRequest.STATUS_PENDING,
            )
        else:
            qs = AutoApiExecuteRequest.objects.filter(
                applicant=request.user,
                team_id=profile.team_id,
            )

    rows = [_serialize_request(row) for row in qs.order_by('-created_at')[:100]]
    payload = success_payload()
    payload['data'] = rows
    payload['totalAccount'] = len(rows)
    return JsonResponse(payload)


@csrf_exempt
@require_http_methods(['POST'])
def review_execute_request(request):
    """POST /api/autoApi/executeRequest/review。action 为 approve 或 reject。

    通过后先把状态改成 approved 再起线程，线程失败不会把状态改回去。
    """
    try:
        if not can_review_execute_request(request.user):
            return permission_denied_response('仅测试 Owner 可审批。')
        data = json.loads(request.body)
        req_id = data['id']
        action = data['action']
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except (json.JSONDecodeError, KeyError, TypeError):
        return JsonResponse({**fail_payload(), 'message': 'Invalid request body.'}, status=400)

    if is_platform_admin(request.user):
        try:
            row = AutoApiExecuteRequest.objects.get(id=req_id)
        except AutoApiExecuteRequest.DoesNotExist:
            return JsonResponse({**fail_payload(), 'message': 'Request not found.'}, status=404)
    else:
        profile = require_profile(request.user)
        try:
            row = AutoApiExecuteRequest.objects.get(id=req_id, team_id=profile.team_id)
        except AutoApiExecuteRequest.DoesNotExist:
            return JsonResponse({**fail_payload(), 'message': 'Request not found.'}, status=404)

    if row.status != AutoApiExecuteRequest.STATUS_PENDING:
        return permission_denied_response('申请已处理')

    if action == 'reject':
        row.status = AutoApiExecuteRequest.STATUS_REJECTED
        row.reviewer = request.user
        row.review_message = (data.get('message') or '')[:500]
        row.reviewed_at = timezone.now()
        row.save(update_fields=['status', 'reviewer', 'review_message', 'reviewed_at'])
        payload = success_payload()
        payload['data'] = _serialize_request(row)
        return JsonResponse(payload)

    if action != 'approve':
        return JsonResponse({**fail_payload(), 'message': 'Invalid action.'}, status=400)

    row.status = AutoApiExecuteRequest.STATUS_APPROVED
    row.reviewer = request.user
    row.review_message = (data.get('message') or '')[:500]
    row.reviewed_at = timezone.now()
    row.save(update_fields=['status', 'reviewer', 'review_message', 'reviewed_at'])

    thread = threading.Thread(
        target=_execute_approved_request,
        args=(row.id,),
        daemon=True,
    )
    thread.start()

    payload = success_payload()
    payload['data'] = _serialize_request(row)
    return JsonResponse(payload)


@csrf_exempt
@require_http_methods(['POST'])
def cancel_execute_request(request):
    """POST /api/autoApi/executeRequest/cancel。只能撤销自己的、仍是 pending 的申请。"""
    try:
        if not can_submit_execute_request(request.user):
            return permission_denied_response('开发仅可查看与申请执行。')
        data = json.loads(request.body)
        req_id = data['id']
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except (json.JSONDecodeError, KeyError, TypeError):
        return JsonResponse({**fail_payload(), 'message': 'Invalid request body.'}, status=400)

    try:
        row = AutoApiExecuteRequest.objects.get(
            id=req_id,
            applicant=request.user,
            status=AutoApiExecuteRequest.STATUS_PENDING,
        )
    except AutoApiExecuteRequest.DoesNotExist:
        return JsonResponse({**fail_payload(), 'message': 'Request not found.'}, status=404)

    row.status = AutoApiExecuteRequest.STATUS_CANCELLED
    row.reviewed_at = timezone.now()
    row.save(update_fields=['status', 'reviewed_at'])
    payload = success_payload()
    payload['data'] = _serialize_request(row)
    return JsonResponse(payload)


def _execute_approved_request(request_id):
    try:
        row = AutoApiExecuteRequest.objects.select_related('team').get(id=request_id)
    except AutoApiExecuteRequest.DoesNotExist:
        return
    runner = CaseRunner()
    created_by = row.applicant.get_username()
    if row.request_type == AutoApiExecuteRequest.TYPE_SINGLE:
        run = runner.run_single(
            row.case_name,
            team_id=row.team_id,
            created_by=created_by,
            stop_on_fail=row.stop_on_fail,
        )
    else:
        run = runner.run_group(
            row.group,
            team_id=row.team_id,
            created_by=created_by,
            trigger='approved',
            stop_on_fail=row.stop_on_fail,
        )
    if run is not None:
        row.run = run
        row.save(update_fields=['run'])


def _as_bool(value, default=None):
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ('1', 'true', 'yes')
