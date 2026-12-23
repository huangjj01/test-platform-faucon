"""从已通过的评审用例生成自动化草稿。不落库、不执行。

测试和管理员可用；Bearer Token 还要 case:write。评审用例必须是 accepted。
模型未配置或 Redis 不可用时拒绝。
"""

import json
import logging
import time

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from app.auto_api import case_draft, llm_client, review_case
from app.auto_api.case_draft import DraftModelError, DraftRateLimited, DraftUnavailable
from app.auto_api.llm_client import LlmError
from app.models import AutoApiInfo, ReviewCase, Team
from app.permissions.auto_api import (
    PermissionDenied,
    ProfileNotConfigured,
    permission_denied_response,
    profile_not_configured_response,
    resolve_team_for_write,
)
from app.permissions.scopes import SCOPE_CASE_WRITE, ScopeDenied, require_scope, scope_denied_response
from app.views.responses import fail_payload, success_payload

logger = logging.getLogger(__name__)

_MAX_SPEC = 30000
_MAX_GROUP = 100
_MAX_HOST = 256


class _ReviewNotFound(Exception):
    pass


class _ReviewNotAccepted(Exception):
    pass


@csrf_exempt
@require_http_methods(['POST'])
def generate_case_draft(request):
    """POST /api/autoApi/generateCaseDraft。入参是已通过的评审用例。确认后仍走 addApiCase。"""
    started = time.monotonic()
    try:
        data = json.loads(request.body or b'')
        fields = _parse_request(data)
        team = resolve_team_for_write(request.user, data)
        require_scope(request, SCOPE_CASE_WRITE)
        review = _accepted_review_case(request.user, fields['review_case_id'])
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except PermissionDenied as exc:
        return permission_denied_response(exc.message)
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    except Team.DoesNotExist:
        return _invalid_body()
    except _ReviewNotFound:
        return _message(404, 'Review case not found.')
    except _ReviewNotAccepted:
        return _message(400, 'Review case is not accepted.')
    except (json.JSONDecodeError, TypeError, ValueError):
        return _invalid_body()

    if team is None:
        return _invalid_body()
    if not llm_client.configured():
        _log(request, review.team, started, 503, None, None)
        return _message(503, 'Case draft generation is disabled.')

    def complete(messages):
        case_draft.consume_draft_quota(request.user.id)
        return llm_client.complete(messages)

    try:
        result = case_draft.generate_drafts(
            requirement=review_case.format_review_case(review),
            group=fields['group'],
            host=fields['host'],
            spec=fields['spec'],
            taken_names=set(AutoApiInfo.objects.filter(team=review.team).values_list('name', flat=True)),
            example_steps=case_draft.load_example_steps(request.user, review.team, fields['group']),
            complete=complete,
            preferred_name=review.title,
        )
    except DraftRateLimited:
        _log(request, review.team, started, 429, None, None)
        return _message(429, 'Case draft rate limit exceeded.')
    except DraftUnavailable:
        _log(request, review.team, started, 503, None, None)
        return _message(503, 'Case draft generation is unavailable.')
    except (LlmError, DraftModelError) as exc:
        _log(request, review.team, started, 502, None, None)
        payload = fail_payload()
        payload['message'] = 'Case draft model request failed.'
        payload['detail'] = exc.detail
        return JsonResponse(payload, status=502)

    _log(request, review.team, started, 200, result.valid, result.repaired)
    payload = success_payload()
    payload['data'] = {
        'valid': result.valid,
        'repaired': result.repaired,
        'review_case_id': review.id,
        'cases': result.cases,
    }
    if not result.valid:
        payload['data']['errors'] = result.errors
    return JsonResponse(payload)


def _accepted_review_case(user, case_id):
    row = review_case.visible_review_cases(user).filter(id=case_id).first()
    if row is None:
        raise _ReviewNotFound()
    if row.status != ReviewCase.STATUS_ACCEPTED:
        raise _ReviewNotAccepted()
    return row


def _parse_request(data):
    if not isinstance(data, dict):
        raise ValueError('invalid')
    group = data.get('group')
    host = data.get('host')
    spec = data.get('spec', '')
    if not isinstance(group, str) or not isinstance(host, str):
        raise ValueError('invalid')
    if spec is None:
        spec = ''
    if not isinstance(spec, str):
        raise ValueError('invalid')
    if 'review_case_id' not in data or isinstance(data.get('review_case_id'), bool):
        raise ValueError('invalid')
    try:
        review_case_id = int(data.get('review_case_id'))
    except (TypeError, ValueError):
        raise ValueError('invalid')
    group = group.strip()
    host = host.strip()
    if not group or len(group) > _MAX_GROUP:
        raise ValueError('invalid')
    if len(host) > _MAX_HOST or not host.lower().startswith(('http://', 'https://')):
        raise ValueError('invalid')
    if len(spec) > _MAX_SPEC:
        raise ValueError('invalid')
    return {
        'review_case_id': review_case_id,
        'group': group,
        'host': host,
        'spec': spec,
    }


def _invalid_body():
    return _message(400, 'Invalid request body.')


def _message(status, message):
    payload = fail_payload()
    payload['message'] = message
    return JsonResponse(payload, status=status)


def _log(request, team, started, status, valid, repaired):
    elapsed_ms = int((time.monotonic() - started) * 1000)
    logger.info(
        'case draft user_id=%s team_id=%s model=%s valid=%s repaired=%s status=%s elapsed_ms=%s',
        getattr(request.user, 'id', ''),
        getattr(team, 'id', ''),
        getattr(settings, 'LLM_MODEL', ''),
        valid,
        repaired,
        status,
        elapsed_ms,
    )

