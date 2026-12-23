"""接口自动化的用例管理和执行入口。

写操作用 csrf_exempt 的函数视图，因为前端和 CLI 都以 JSON 调用、不一定带 CSRF token；
登录态由 LoginRequiredMiddleware 保证。列表用 DRF 的 APIView，好接分页。

执行是异步的：接口先落一条 status=running 的 AutoApiRun，立刻返回 run_id，
真正发请求在 daemon 线程里。进程退出时线程会被杀掉，那条 run 会停在 running。

带 schedule_time + schedule_unit 时，除了马上跑一次，还会注册一个周期任务
（job id 为 ``{team_id}:{group}``）。同 id 已存在则拒绝，避免静默覆盖。
"""

import json
import logging
import threading

from apscheduler.triggers.interval import IntervalTrigger
from django.http import JsonResponse
from django.conf import settings
from django.db import transaction
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from rest_framework.views import APIView

from app.auto_api.assertions import normalize_assertions, normalize_extracts, sync_legacy_fields
from app.auto_api.repository import CaseRepository
from app.auto_api.runner import CaseRunner
from app.auto_api.scheduler import get_scheduler
from app.models import AutoApiInfo, AutoApiRun
from app.permissions.auto_api import (
    CaseNotFound,
    PermissionDenied,
    ProfileNotConfigured,
    can_execute_direct,
    can_mutate_cases,
    can_view_cases,
    case_not_found_response,
    cases_queryset,
    get_team_case,
    is_platform_admin,
    permission_denied_response,
    profile_not_configured_response,
    require_profile,
    resolve_team_for_write,
)
from app.permissions.scopes import (
    SCOPE_CASE_DELETE,
    SCOPE_CASE_EXECUTE,
    SCOPE_CASE_READ,
    SCOPE_CASE_WRITE,
    require_scope,
    scope_denied_response,
    ScopeDenied,
)
from app.serializers import AutoApiInfoSerializer
from app.views.pagination import StandardPagination
from app.views.responses import fail_payload, success_payload

logger = logging.getLogger(__name__)


class ApiCaseListView(APIView):
    """GET /api/getApiCaseList。管理员可用 team_id 过滤；其他人只能看到本团队。"""

    def get(self, request, format=None):
        try:
            if not can_view_cases(request.user):
                return permission_denied_response()
            require_scope(request, SCOPE_CASE_READ)
            queryset = cases_queryset(request.user).prefetch_related(
                'assertion_rows',
                'steps__assertion_rows',
            ).order_by('-group', '-create_time')
        except ProfileNotConfigured:
            return profile_not_configured_response()
        except ScopeDenied as exc:
            return scope_denied_response(exc.scope)

        group = request.GET.get('group')
        if group:
            queryset = queryset.filter(group=group)
        if is_platform_admin(request.user):
            team_id = request.GET.get('team_id')
            if team_id:
                queryset = queryset.filter(team_id=team_id)

        count = queryset.count()
        page = StandardPagination().paginate_queryset(queryset=queryset, request=request, view=self)
        ser = AutoApiInfoSerializer(instance=page, many=True)
        response_data = success_payload()
        response_data['totalAccount'] = count
        response_data['data'] = ser.data
        return JsonResponse(response_data)


@csrf_exempt
@require_http_methods(['POST'])
def add_case(request):
    """POST /api/addApiCase。按 team + name 做 update_or_create，同名即覆盖。

    body 里有非空 steps 时按多步骤保存；否则用顶层的 host/uri/assertions 收成单步。
    """
    try:
        data = json.loads(request.body)
        name = data['name']
        team = resolve_team_for_write(request.user, data)
        require_scope(request, SCOPE_CASE_WRITE)
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except PermissionDenied as exc:
        return permission_denied_response(exc.message)
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    except (json.JSONDecodeError, KeyError, TypeError):
        return JsonResponse({**fail_payload(), 'message': 'Invalid request body.'}, status=400)

    raw_steps = data.get('steps')
    if isinstance(raw_steps, list) and raw_steps:
        steps = []
        for spec in raw_steps:
            if not isinstance(spec, dict):
                continue
            steps.append(_normalize_step(spec, data))
        if not steps:
            return JsonResponse({**fail_payload(), 'message': 'steps must contain at least one interface.'}, status=400)
        first = steps[0]
        assertions = first['assertions']
        status_expect, assertion_data = sync_legacy_fields(assertions)
        defaults = {
            'host': first.get('host', ''),
            'uri': first.get('uri', ''),
            'group': data.get('group', ''),
            'assertion': status_expect,
            'method': first.get('method') or 'GET',
            'assertion_data': assertion_data,
            'assertions': json.dumps(assertions, ensure_ascii=False),
            'headers': _as_text(first.get('headers')),
            'query': _as_text(first.get('query')),
            'body': _as_text(first.get('body')),
            'stop_on_fail': _as_bool(data.get('stop_on_fail'), False),
        }
        case, _created = AutoApiInfo.objects.update_or_create(
            team=team,
            name=name,
            defaults=defaults,
        )
        CaseRepository.replace_steps(case, steps)
        return JsonResponse(success_payload())

    assertions = normalize_assertions(
        data.get('assertions'),
        data.get('assertion') or 200,
        data.get('assertion_data') or data.get('assertionData'),
    )
    status_expect, assertion_data = sync_legacy_fields(assertions)
    defaults = {
        'host': data.get('host', ''),
        'uri': data.get('uri', ''),
        'group': data.get('group', ''),
        'assertion': status_expect,
        'method': (data.get('method') or 'GET').upper(),
        'assertion_data': assertion_data,
        'assertions': json.dumps(assertions, ensure_ascii=False),
        'headers': _as_text(data.get('headers')),
        'query': _as_text(data.get('query')),
        'body': _as_text(data.get('body')),
        'stop_on_fail': _as_bool(data.get('stop_on_fail'), False),
    }
    case, _created = AutoApiInfo.objects.update_or_create(
        team=team,
        name=name,
        defaults=defaults,
    )
    CaseRepository.replace_as_single(case, assertions)
    return JsonResponse(success_payload())


@csrf_exempt
@require_http_methods(['POST'])
def delete_case(request):
    """POST /api/delApiCase。开发角色会被拒绝；跨团队的名称返回 404。"""
    try:
        data = json.loads(request.body)
        name = data['name']
        if not can_mutate_cases(request.user):
            return permission_denied_response('开发仅可查看与申请执行。')
        require_scope(request, SCOPE_CASE_DELETE)
        case = get_team_case(request.user, name)
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except CaseNotFound:
        return case_not_found_response()
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    except (json.JSONDecodeError, KeyError, TypeError):
        return JsonResponse({**fail_payload(), 'message': 'Invalid request body.'}, status=400)

    case.delete()
    return JsonResponse(success_payload())


@csrf_exempt
@require_http_methods(['POST'])
def execute_cases(request):
    """POST /api/exeTesting。测试和管理员直接跑一个分组；开发必须走执行申请。

    stop_on_fail 缺省时传 None，由每条用例自己的配置决定。
    """
    try:
        if not can_execute_direct(request.user):
            return permission_denied_response('请使用申请执行，由测试 Owner 审批后执行')
        require_scope(request, SCOPE_CASE_EXECUTE)
        data = json.loads(request.body)
        group = data['group']
        team_id = _resolve_team_id(request.user, data)
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    except (json.JSONDecodeError, KeyError, TypeError):
        return JsonResponse({**fail_payload(), 'message': 'Invalid request body.'}, status=400)

    accounts = data.get('accounts', '')
    created_by = request.user.get_username() if request.user.is_authenticated else ''
    stop_on_fail = _as_bool(data.get('stop_on_fail'), None)
    schedule_time = data.get('schedule_time')
    schedule_unit = data.get('schedule_unit')
    job_id = _schedule_job_id(team_id, group)
    if schedule_time and schedule_unit and not settings.ENABLE_SCHEDULERS:
        return JsonResponse({"code": 503, "message": "Scheduler disabled on this instance"}, status=503)
    run = AutoApiRun.objects.create(
        team_id=team_id,
        group=group,
        trigger='schedule' if schedule_time and schedule_unit else 'manual',
        status='running',
        created_by=created_by or (accounts or ''),
    )

    if schedule_time and schedule_unit:
        scheduler = get_scheduler()
        if scheduler.get_job(job_id):
            run.delete()
            fail = fail_payload()
            fail['message'] = 'The task already exists.'
            return JsonResponse(fail)
        trigger = _build_trigger(schedule_unit, int(schedule_time))
        if trigger is None:
            run.delete()
            fail = fail_payload()
            fail['message'] = '不支持的时间单位'
            return JsonResponse(fail)
        scheduler.add_job(
            _run_job,
            trigger,
            id=job_id,
            replace_existing=True,
            args=[group, team_id, accounts, created_by, stop_on_fail, None],
        )

    thread = threading.Thread(
        target=_run_job,
        name=job_id,
        args=(group, team_id, accounts, created_by, stop_on_fail, run.id),
        daemon=True,
    )
    transaction.on_commit(thread.start)
    payload = success_payload()
    payload['data'] = {'run_id': run.id}
    return JsonResponse(payload)


@csrf_exempt
@require_http_methods(['POST'])
def stop_scheduled_job(request):
    """POST /api/stopTesting。只移除周期任务，不打断已经在跑的那一次。"""
    try:
        if not can_execute_direct(request.user):
            return permission_denied_response('请使用申请执行，由测试 Owner 审批后执行')
        require_scope(request, SCOPE_CASE_EXECUTE)
        data = json.loads(request.body)
        group = data.get('group')
        team_id = _resolve_team_id(request.user, data)
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    except (json.JSONDecodeError, TypeError):
        return JsonResponse({**fail_payload(), 'message': 'Invalid request body.'}, status=400)
    if not group:
        return JsonResponse({**fail_payload(), 'message': 'group is required.'}, status=400)

    job_id = _schedule_job_id(team_id, group)
    if not settings.ENABLE_SCHEDULERS:
        return JsonResponse({"code": 503, "message": "Scheduler disabled on this instance"}, status=503)
    job = get_scheduler().get_job(job_id)
    if not job:
        fail = fail_payload()
        fail['message'] = f'未找到定时任务 {group}'
        return JsonResponse(fail)
    get_scheduler().remove_job(job_id)
    return JsonResponse(success_payload())


@csrf_exempt
@require_http_methods(['POST'])
def execute_single_case(request):
    """POST /api/singleInterfaceTest。先确认用例对当前用户可见，再异步执行。"""
    try:
        if not can_execute_direct(request.user):
            return permission_denied_response('请使用申请执行，由测试 Owner 审批后执行')
        require_scope(request, SCOPE_CASE_EXECUTE)
        data = json.loads(request.body)
        name = data['name']
        team_id = _resolve_team_id(request.user, data)
        get_team_case(request.user, name)
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except CaseNotFound:
        return case_not_found_response()
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    except (json.JSONDecodeError, KeyError, TypeError):
        return JsonResponse({**fail_payload(), 'message': 'Invalid request body.'}, status=400)

    accounts = data.get('accounts', '')
    created_by = request.user.get_username() if request.user.is_authenticated else ''
    stop_on_fail = _as_bool(data.get('stop_on_fail'), None)
    run = AutoApiRun.objects.create(
        team_id=team_id,
        case_name=name,
        group='',
        trigger='single',
        status='running',
        created_by=created_by or (accounts or ''),
    )
    thread = threading.Thread(
        target=_run_single_job,
        name=name,
        args=(run.id, name, team_id, accounts, created_by, stop_on_fail),
        daemon=True,
    )
    transaction.on_commit(thread.start)
    payload = success_payload()
    payload['data'] = {'run_id': run.id}
    return JsonResponse(payload)


def _run_job(group, team_id, accounts, created_by='', stop_on_fail=None, run_id=None):
    run = None
    if run_id is not None:
        run = AutoApiRun.objects.filter(id=run_id).first()
    CaseRunner().run_group(
        group,
        team_id=team_id,
        accounts=accounts,
        trigger=run.trigger if run else 'manual',
        created_by=created_by,
        stop_on_fail=stop_on_fail,
        run=run,
    )


def _run_single_job(run_id, name, team_id, accounts, created_by, stop_on_fail):
    run = AutoApiRun.objects.filter(id=run_id).first()
    CaseRunner().run_single(
        name,
        team_id=team_id,
        accounts=accounts,
        created_by=created_by,
        stop_on_fail=stop_on_fail,
        run=run,
    )


def _resolve_team_id(user, data=None):
    """管理员不传 team_id 时返回 None，runner 会跨团队按名称查找。"""
    if is_platform_admin(user):
        team_id = (data or {}).get('team_id')
        if team_id is not None:
            return int(team_id)
        return None
    profile = require_profile(user)
    return profile.team_id


def _schedule_job_id(team_id, group):
    return f'{team_id or "all"}:{group}'


def _build_trigger(unit, value):
    if unit in ('min', 'minute', 'minutes'):
        return IntervalTrigger(minutes=value)
    if unit in ('hour', 'hours'):
        return IntervalTrigger(hours=value)
    if unit in ('day', 'days'):
        return IntervalTrigger(days=value)
    return None


def _as_bool(value, default=None):
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ('1', 'true', 'yes')


def _as_text(value):
    if value is None:
        return ''
    if isinstance(value, (dict, list)):
        return json.dumps(value)
    return str(value)


def _normalize_step(spec, case_data):
    assertions = normalize_assertions(
        spec.get('assertions'),
        spec.get('assertion') or 200,
        spec.get('assertion_data') or spec.get('assertionData'),
    )
    return {
        'name': spec.get('name') or '',
        'host': spec.get('host') or case_data.get('host') or '',
        'uri': spec.get('uri') or '',
        'method': (spec.get('method') or case_data.get('method') or 'GET').upper(),
        'headers': spec.get('headers') if spec.get('headers') is not None else {},
        'query': spec.get('query') if spec.get('query') is not None else {},
        'body': spec.get('body'),
        'extracts': normalize_extracts(spec.get('extracts')),
        'assertions': assertions,
    }
