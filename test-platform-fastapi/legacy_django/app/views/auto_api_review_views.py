"""可评审用例：列出 skill、按需求生成、修改、通过或驳回。

生成结果落库，status 为 draft。通过之后才能调用 generateCaseDraft。
"""

import json
import logging
import time

from django.conf import settings
from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from app.auto_api import case_draft, llm_client, review_case
from app.auto_api.case_draft import DraftModelError, DraftRateLimited, DraftUnavailable
from app.auto_api.llm_client import LlmError
from app.models import ReviewCase, Team
from app.permissions.auto_api import (
    PermissionDenied,
    ProfileNotConfigured,
    can_view_cases,
    permission_denied_response,
    profile_not_configured_response,
    resolve_team_for_write,
)
from app.permissions.scopes import (
    SCOPE_CASE_READ,
    SCOPE_CASE_WRITE,
    ScopeDenied,
    require_scope,
    scope_denied_response,
)
from app.views.responses import fail_payload, success_payload

logger = logging.getLogger(__name__)

_MAX_REQUIREMENT = 8000


@require_http_methods(['GET'])
def list_skills(request):
    """GET /api/autoApi/reviewSkills。不调用模型。"""
    try:
        if not can_view_cases(request.user):
            return permission_denied_response()
        require_scope(request, SCOPE_CASE_READ)
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    payload = success_payload()
    payload['data'] = review_case.list_skills()
    return JsonResponse(payload)


@require_http_methods(['GET'])
def list_review_cases(request):
    """GET /api/autoApi/reviewCases。可按 status=draft|accepted|rejected 过滤。"""
    try:
        if not can_view_cases(request.user):
            return permission_denied_response()
        require_scope(request, SCOPE_CASE_READ)
        status = (request.GET.get('status') or '').strip()
        if status and status not in (
            ReviewCase.STATUS_DRAFT,
            ReviewCase.STATUS_ACCEPTED,
            ReviewCase.STATUS_REJECTED,
        ):
            return _invalid_body()
        rows = review_case.visible_review_cases(request.user)
        if status:
            rows = rows.filter(status=status)
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    payload = success_payload()
    payload['data'] = [review_case.serialize_review_case(row) for row in rows[:200]]
    return JsonResponse(payload)


@csrf_exempt
@require_http_methods(['POST'])
def generate_review_cases(request):
    """POST /api/autoApi/generateReviewCases。保存草稿，不生成自动化用例。"""
    started = time.monotonic()
    try:
        data = json.loads(request.body or b'')
        requirement, skills = _parse_generate(data)
        team = resolve_team_for_write(request.user, data)
        require_scope(request, SCOPE_CASE_WRITE)
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except PermissionDenied as exc:
        return permission_denied_response(exc.message)
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    except Team.DoesNotExist:
        return _invalid_body()
    except (json.JSONDecodeError, TypeError, ValueError):
        return _invalid_body()

    if team is None:
        return _invalid_body()
    if not llm_client.configured():
        _log(request, team, started, 503, None, None)
        return _message(503, 'Case draft generation is disabled.')

    def complete(messages):
        case_draft.consume_draft_quota(request.user.id)
        return llm_client.complete(messages)

    try:
        result = review_case.generate_review_cases(requirement, skills, complete)
    except DraftRateLimited:
        _log(request, team, started, 429, None, None)
        return _message(429, 'Case draft rate limit exceeded.')
    except DraftUnavailable:
        _log(request, team, started, 503, None, None)
        return _message(503, 'Case draft generation is unavailable.')
    except (LlmError, DraftModelError) as exc:
        _log(request, team, started, 502, None, None)
        payload = fail_payload()
        payload['message'] = 'Case draft model request failed.'
        payload['detail'] = exc.detail
        return JsonResponse(payload, status=502)

    saved = []
    if result.valid:
        username = request.user.get_username() if request.user.is_authenticated else ''
        with transaction.atomic():
            for item in result.cases:
                row = ReviewCase.objects.create(
                    team=team,
                    title=item['title'],
                    precondition=item['precondition'],
                    priority=item['priority'],
                    skill=item['skill'],
                    steps=review_case.dump_steps(item['steps']),
                    requirement=requirement,
                    status=ReviewCase.STATUS_DRAFT,
                    created_by=username,
                )
                saved.append(row)
    _log(request, team, started, 200, result.valid, result.repaired)
    payload = success_payload()
    payload['data'] = {
        'valid': result.valid,
        'repaired': result.repaired,
        'cases': [review_case.serialize_review_case(row) for row in saved],
    }
    if not result.valid:
        payload['data']['errors'] = result.errors
    return JsonResponse(payload)


@csrf_exempt
@require_http_methods(['POST'])
def update_review_case(request):
    """POST /api/autoApi/reviewCase。修改后退回 draft。"""
    try:
        data = json.loads(request.body or b'')
        fields = review_case.parse_edited_case(data)
        case_id = _case_id(data)
        resolve_team_for_write(request.user, data)
        require_scope(request, SCOPE_CASE_WRITE)
        row = _get_row(request.user, case_id)
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except PermissionDenied as exc:
        return permission_denied_response(exc.message)
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    except _NotFound:
        return _not_found()
    except (json.JSONDecodeError, TypeError, ValueError):
        return _invalid_body()

    row.title = fields['title']
    row.precondition = fields['precondition']
    row.priority = fields['priority']
    row.steps = review_case.dump_steps(fields['steps'])
    row.status = ReviewCase.STATUS_DRAFT
    row.save(update_fields=['title', 'precondition', 'priority', 'steps', 'status', 'updated_time'])
    payload = success_payload()
    payload['data'] = review_case.serialize_review_case(row)
    return JsonResponse(payload)


@csrf_exempt
@require_http_methods(['POST'])
def decide_review_case(request):
    """POST /api/autoApi/reviewCase/decision。status 为 accepted 或 rejected。"""
    try:
        data = json.loads(request.body or b'')
        if not isinstance(data, dict):
            raise ValueError('invalid')
        status = data.get('status')
        if status not in (ReviewCase.STATUS_ACCEPTED, ReviewCase.STATUS_REJECTED):
            raise ValueError('invalid')
        case_id = _case_id(data)
        resolve_team_for_write(request.user, data)
        require_scope(request, SCOPE_CASE_WRITE)
        row = _get_row(request.user, case_id)
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except PermissionDenied as exc:
        return permission_denied_response(exc.message)
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    except _NotFound:
        return _not_found()
    except (json.JSONDecodeError, TypeError, ValueError):
        return _invalid_body()

    row.status = status
    row.save(update_fields=['status', 'updated_time'])
    payload = success_payload()
    payload['data'] = review_case.serialize_review_case(row)
    return JsonResponse(payload)


class _NotFound(Exception):
    pass


def _get_row(user, case_id):
    row = review_case.visible_review_cases(user).filter(id=case_id).first()
    if row is None:
        raise _NotFound()
    return row


def _case_id(data):
    if not isinstance(data, dict) or 'id' not in data or isinstance(data.get('id'), bool):
        raise ValueError('invalid')
    try:
        return int(data.get('id'))
    except (TypeError, ValueError):
        raise ValueError('invalid')


def _parse_generate(data):
    if not isinstance(data, dict):
        raise ValueError('invalid')
    requirement = data.get('requirement')
    if not isinstance(requirement, str):
        raise ValueError('invalid')
    requirement = requirement.strip()
    if not requirement or len(requirement) > _MAX_REQUIREMENT:
        raise ValueError('invalid')
    skills = review_case.selected_skills(data.get('skills'))
    return requirement, skills


def _not_found():
    return _message(404, 'Review case not found.')


def _invalid_body():
    return _message(400, 'Invalid request body.')


def _message(status, message):
    payload = fail_payload()
    payload['message'] = message
    return JsonResponse(payload, status=status)


def _log(request, team, started, status, valid, repaired):
    logger.info(
        'review case user_id=%s team_id=%s model=%s valid=%s repaired=%s status=%s elapsed_ms=%s',
        getattr(request.user, 'id', ''),
        getattr(team, 'id', ''),
        getattr(settings, 'LLM_MODEL', ''),
        valid,
        repaired,
        status,
        int((time.monotonic() - started) * 1000),
    )
