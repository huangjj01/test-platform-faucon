"""UI 自动化的项目、用例和单次执行。

写接口 csrf_exempt，登录由 LoginRequiredMiddleware 保证。
执行立刻返回 run_id，浏览器在容器线程里跑。
"""

import json
import os
import re

from django.db.models import ProtectedError
from django.http import FileResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from rest_framework.exceptions import NotFound
from rest_framework.views import APIView

from app.auto_api.json_util import dumps_json, parse_maybe_json
from app.models import UiCase, UiSecret
from app.permissions.auto_api import (
    CaseNotFound,
    PermissionDenied,
    ProfileNotConfigured,
    can_execute_direct,
    can_mutate_cases,
    can_view_cases,
    case_not_found_response,
    permission_denied_response,
    profile_not_configured_response,
    resolve_team_for_write,
)
from app.permissions.scopes import (
    SCOPE_UI_EXECUTE,
    SCOPE_UI_READ,
    SCOPE_UI_WRITE,
    ScopeDenied,
    require_scope,
    scope_denied_response,
)
from app.permissions.ui_auto import (
    RunNotFound,
    conflict,
    get_case,
    get_project,
    get_run,
    project_not_found_response,
    projects_queryset,
    run_not_found_response,
    cases_queryset,
)
from app.ui_auto.job_runner import CaseBusy, JobLimitReached, start_case, stop_run
from app.ui_auto.paths import abs_under_root, project_storage_relative, write_private
from app.ui_auto.repository import DuplicateName, empty_case, save_case, save_project
from app.ui_auto.validate import validate_case_payload, validate_project_payload, validate_secret_name
from app.views.pagination import StandardPagination
from app.views.responses import fail_payload, success_payload

_FILE = re.compile(r'^(result\.json|trace\.zip|steps/(?:0|[1-9]\d*)\.png)$')
_STORAGE_LIMIT = 1024 * 1024


@csrf_exempt
@require_http_methods(['GET', 'POST'])
def projects(request):
    if request.method == 'GET':
        return _list_projects(request)
    return _create_project(request)


@csrf_exempt
@require_http_methods(['GET', 'PATCH', 'DELETE'])
def project_detail(request, project_id):
    if request.method == 'GET':
        return _read_project(request, project_id)
    if request.method == 'PATCH':
        return _patch_project(request, project_id)
    return _delete_project(request, project_id)


@csrf_exempt
@require_http_methods(['PUT', 'DELETE'])
def project_secret(request, project_id, name):
    if request.method == 'DELETE':
        return _delete_secret(request, project_id, name)
    return _put_secret(request, project_id, name)


@csrf_exempt
@require_http_methods(['PUT', 'DELETE'])
def project_storage(request, project_id):
    if request.method == 'DELETE':
        return _delete_storage(request, project_id)
    return _put_storage(request, project_id)


@csrf_exempt
@require_http_methods(['GET', 'POST'])
def cases(request):
    if request.method == 'GET':
        return _list_cases(request)
    return _create_case(request)


@csrf_exempt
@require_http_methods(['GET', 'PUT', 'DELETE'])
def case_detail(request, case_id):
    if request.method == 'GET':
        return _read_case(request, case_id)
    if request.method == 'PUT':
        return _update_case(request, case_id)
    return _delete_case(request, case_id)


@csrf_exempt
@require_http_methods(['POST'])
def validate_case(request):
    try:
        if not can_view_cases(request.user):
            return permission_denied_response()
        require_scope(request, SCOPE_UI_READ)
        data = _json_body(request)
        project = get_project(request.user, data.get('project_id'))
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    except CaseNotFound:
        return project_not_found_response()
    except (json.JSONDecodeError, TypeError, ValueError):
        return _bad_body()
    names = list(project.secrets.values_list('name', flat=True))
    errors = validate_case_payload(data, names, project.base_url)
    payload = success_payload()
    payload['data'] = {'valid': not errors, 'errors': errors}
    return JsonResponse(payload)


@csrf_exempt
@require_http_methods(['POST'])
def run_case(request, case_id):
    try:
        if not can_execute_direct(request.user):
            return permission_denied_response('请使用申请执行，由测试 Owner 审批后执行')
        require_scope(request, SCOPE_UI_EXECUTE)
        case = get_case(request.user, case_id)
        created_by = request.user.get_username() if request.user.is_authenticated else ''
        run_id = start_case(case, created_by=created_by)
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    except CaseNotFound:
        return case_not_found_response()
    except CaseBusy:
        return conflict('Case is running.')
    except JobLimitReached:
        return conflict('UI job limit reached.')
    payload = success_payload()
    payload['data'] = {'run_id': run_id}
    return JsonResponse(payload)


@require_http_methods(['GET'])
def run_detail(request, run_id):
    try:
        if not can_view_cases(request.user):
            return permission_denied_response()
        require_scope(request, SCOPE_UI_READ)
        run = get_run(request.user, run_id)
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    except RunNotFound:
        return run_not_found_response()
    payload = success_payload()
    payload['data'] = _run_payload(run)
    return JsonResponse(payload)


@csrf_exempt
@require_http_methods(['POST'])
def run_stop(request, run_id):
    try:
        if not can_execute_direct(request.user):
            return permission_denied_response('请使用申请执行，由测试 Owner 审批后执行')
        require_scope(request, SCOPE_UI_EXECUTE)
        run = get_run(request.user, run_id)
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    except RunNotFound:
        return run_not_found_response()
    stop_run(run)
    return JsonResponse(success_payload())


@require_http_methods(['GET'])
def run_file(request, run_id, path):
    try:
        if not can_view_cases(request.user):
            return permission_denied_response()
        require_scope(request, SCOPE_UI_READ)
        run = get_run(request.user, run_id)
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    except RunNotFound:
        return run_not_found_response()
    target = _resolve_file(run, path)
    if not target:
        return run_not_found_response()
    return FileResponse(open(target, 'rb'), as_attachment=False, filename=os.path.basename(target))


def _list_projects(request):
    try:
        if not can_view_cases(request.user):
            return permission_denied_response()
        require_scope(request, SCOPE_UI_READ)
        queryset = projects_queryset(request.user).prefetch_related('secrets').order_by('id')
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    return _page(request, queryset, _project_payload)


def _create_project(request):
    try:
        if not can_mutate_cases(request.user):
            return permission_denied_response('开发仅可查看与申请执行。')
        require_scope(request, SCOPE_UI_WRITE)
        data = _json_body(request)
        team = resolve_team_for_write(request.user, data)
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except PermissionDenied as exc:
        return permission_denied_response(exc.message)
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    except (json.JSONDecodeError, TypeError, ValueError):
        return _bad_body()
    if team is None:
        return _fail('Team is required.', 400)
    errors = validate_project_payload(data, partial=False)
    if errors:
        return _invalid(errors)
    from app.models import UiProject
    project = UiProject(team=team)
    try:
        save_project(project, data, partial=False)
    except DuplicateName:
        return _fail('Project name already exists.', 400)
    return _ok(_project_payload(project))


def _read_project(request, project_id):
    try:
        if not can_view_cases(request.user):
            return permission_denied_response()
        require_scope(request, SCOPE_UI_READ)
        project = get_project(request.user, project_id)
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    except CaseNotFound:
        return project_not_found_response()
    return _ok(_project_payload(project))


def _patch_project(request, project_id):
    try:
        if not can_mutate_cases(request.user):
            return permission_denied_response('开发仅可查看与申请执行。')
        require_scope(request, SCOPE_UI_WRITE)
        project = get_project(request.user, project_id)
        data = _json_body(request)
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    except CaseNotFound:
        return project_not_found_response()
    except (json.JSONDecodeError, TypeError, ValueError):
        return _bad_body()
    errors = validate_project_payload(data, partial=True)
    if errors:
        return _invalid(errors)
    try:
        save_project(project, data, partial=True)
    except DuplicateName:
        return _fail('Project name already exists.', 400)
    return _ok(_project_payload(project))


def _delete_project(request, project_id):
    try:
        if not can_mutate_cases(request.user):
            return permission_denied_response('开发仅可查看与申请执行。')
        require_scope(request, SCOPE_UI_WRITE)
        project = get_project(request.user, project_id)
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    except CaseNotFound:
        return project_not_found_response()
    try:
        project.delete()
    except ProtectedError:
        return conflict('Project has cases.')
    _remove_storage_file(project)
    return JsonResponse(success_payload())


def _put_secret(request, project_id, name):
    try:
        if not can_mutate_cases(request.user):
            return permission_denied_response('开发仅可查看与申请执行。')
        require_scope(request, SCOPE_UI_WRITE)
        project = get_project(request.user, project_id)
        data = _json_body(request)
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    except CaseNotFound:
        return project_not_found_response()
    except (json.JSONDecodeError, TypeError, ValueError):
        return _bad_body()
    errors = validate_secret_name(name)
    if errors:
        return _invalid(errors)
    if 'value' not in data or not isinstance(data.get('value'), str):
        return _fail('value 必须是字符串', 400)
    UiSecret.objects.update_or_create(project=project, name=name, defaults={'value': data['value']})
    return JsonResponse(success_payload())


def _delete_secret(request, project_id, name):
    try:
        if not can_mutate_cases(request.user):
            return permission_denied_response('开发仅可查看与申请执行。')
        require_scope(request, SCOPE_UI_WRITE)
        project = get_project(request.user, project_id)
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    except CaseNotFound:
        return project_not_found_response()
    UiSecret.objects.filter(project=project, name=name).delete()
    return JsonResponse(success_payload())


def _put_storage(request, project_id):
    try:
        if not can_mutate_cases(request.user):
            return permission_denied_response('开发仅可查看与申请执行。')
        require_scope(request, SCOPE_UI_WRITE)
        project = get_project(request.user, project_id)
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    except CaseNotFound:
        return project_not_found_response()
    if len(request.body or b'') > _STORAGE_LIMIT:
        return _fail('storage state 超过 1MB', 400)
    try:
        data = _json_body(request)
    except (json.JSONDecodeError, TypeError, ValueError):
        return _bad_body()
    relative = project_storage_relative(project.team_id, project.id)
    path = abs_under_root(relative)
    if not path:
        return _fail('storage path rejected', 400)
    write_private(path, dumps_json(data))
    project.storage_state = relative
    project.save(update_fields=['storage_state'])
    return _ok(_project_payload(project))


def _delete_storage(request, project_id):
    try:
        if not can_mutate_cases(request.user):
            return permission_denied_response('开发仅可查看与申请执行。')
        require_scope(request, SCOPE_UI_WRITE)
        project = get_project(request.user, project_id)
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    except CaseNotFound:
        return project_not_found_response()
    _remove_storage_file(project)
    project.storage_state = ''
    project.save(update_fields=['storage_state'])
    return JsonResponse(success_payload())


def _list_cases(request):
    try:
        if not can_view_cases(request.user):
            return permission_denied_response()
        require_scope(request, SCOPE_UI_READ)
        queryset = cases_queryset(request.user).select_related('project', 'last_run').prefetch_related('steps')
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    group = request.GET.get('group')
    if group:
        queryset = queryset.filter(group=group)
    project_id = request.GET.get('project_id')
    if project_id:
        queryset = queryset.filter(project_id=project_id)
    return _page(request, queryset.order_by('-id'), _case_list_payload)


def _create_case(request):
    try:
        if not can_mutate_cases(request.user):
            return permission_denied_response('开发仅可查看与申请执行。')
        require_scope(request, SCOPE_UI_WRITE)
        data = _json_body(request)
        project = get_project(request.user, data.get('project_id'))
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    except CaseNotFound:
        return project_not_found_response()
    except (json.JSONDecodeError, TypeError, ValueError):
        return _bad_body()
    return _write_case(empty_case(project.team, project), data, project)


def _read_case(request, case_id):
    try:
        if not can_view_cases(request.user):
            return permission_denied_response()
        require_scope(request, SCOPE_UI_READ)
        case = get_case(request.user, case_id)
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    except CaseNotFound:
        return case_not_found_response()
    return _ok(_case_detail_payload(case))


def _update_case(request, case_id):
    try:
        if not can_mutate_cases(request.user):
            return permission_denied_response('开发仅可查看与申请执行。')
        require_scope(request, SCOPE_UI_WRITE)
        case = get_case(request.user, case_id)
        data = _json_body(request)
        project = get_project(request.user, data.get('project_id'))
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    except CaseNotFound:
        return case_not_found_response()
    except (json.JSONDecodeError, TypeError, ValueError):
        return _bad_body()
    if case.status == 'running':
        return conflict('Case is running.')
    if project.team_id != case.team_id:
        return project_not_found_response()
    return _write_case(case, data, project)


def _delete_case(request, case_id):
    try:
        if not can_mutate_cases(request.user):
            return permission_denied_response('开发仅可查看与申请执行。')
        require_scope(request, SCOPE_UI_WRITE)
        case = get_case(request.user, case_id)
    except ProfileNotConfigured:
        return profile_not_configured_response()
    except ScopeDenied as exc:
        return scope_denied_response(exc.scope)
    except CaseNotFound:
        return case_not_found_response()
    if case.status == 'running':
        return conflict('Case is running.')
    case.delete()
    return JsonResponse(success_payload())


def _write_case(case, data, project):
    names = list(project.secrets.values_list('name', flat=True))
    errors = validate_case_payload(data, names, project.base_url)
    if errors:
        return _invalid(errors)
    data = dict(data)
    data['project_id'] = project.id
    try:
        save_case(case, data)
    except DuplicateName:
        return _fail('Case name already exists.', 400)
    case = UiCase.objects.select_related('project', 'last_run').prefetch_related('steps').get(id=case.id)
    return _ok(_case_detail_payload(case))


def _project_payload(project):
    names = [row.name for row in project.secrets.all()] if _prefetched(project, 'secrets') else list(
        project.secrets.order_by('name').values_list('name', flat=True)
    )
    return {
        'id': project.id,
        'team_id': project.team_id,
        'name': project.name,
        'base_url': project.base_url,
        'browser': project.browser,
        'viewport_width': project.viewport_width,
        'viewport_height': project.viewport_height,
        'login_path': project.login_path,
        'headless': project.headless,
        'action_timeout_ms': project.action_timeout_ms,
        'case_timeout_s': project.case_timeout_s,
        'has_storage_state': bool(project.storage_state),
        'secret_names': sorted(names),
    }


def _case_list_payload(case):
    steps = list(case.steps.all())
    run = case.last_run
    summary = parse_maybe_json(run.summary, {}) if run is not None else {}
    return {
        'id': case.id,
        'name': case.name,
        'group': case.group,
        'project_id': case.project_id,
        'project_name': case.project.name,
        'step_count': len(steps),
        'step_names': [step.name for step in steps[:3]],
        'status': case.status,
        'last_conclusion': run.conclusion if run is not None else '',
        'last_run_id': run.id if run is not None else None,
        'duration_ms': summary.get('duration_ms') if isinstance(summary, dict) else None,
    }


def _case_detail_payload(case):
    payload = _case_list_payload(case)
    payload['browser'] = case.browser
    payload['stop_on_fail'] = case.stop_on_fail
    payload['steps'] = [
        {
            'seq': step.seq,
            'name': step.name,
            'action': step.action,
            'spec': parse_maybe_json(step.spec, {}),
        }
        for step in case.steps.all()
    ]
    return payload


def _run_payload(run):
    summary = {}
    files = []
    if run.status != 'running':
        summary = parse_maybe_json(run.summary, {})
        if not isinstance(summary, dict):
            summary = {}
        files = _list_files(run)
    return {
        'id': run.id,
        'run_id': run.id,
        'case_id': run.case_id,
        'case_name': run.case_name,
        'status': run.status,
        'conclusion': run.conclusion,
        'exit_code': run.exit_code,
        'trigger': run.trigger,
        'summary': summary,
        'files': files,
        'started_at': run.started_at.isoformat() if run.started_at else None,
        'finished_at': run.finished_at.isoformat() if run.finished_at else None,
    }


def _list_files(run):
    root = abs_under_root(run.artifact_dir)
    if not root or not os.path.isdir(root):
        return []
    found = []
    for name in ('result.json', 'trace.zip'):
        if os.path.isfile(os.path.join(root, name)):
            found.append(name)
    steps_dir = os.path.join(root, 'steps')
    if os.path.isdir(steps_dir):
        for name in sorted(os.listdir(steps_dir)):
            relative = 'steps/' + name
            if _FILE.match(relative):
                found.append(relative)
    return found


def _resolve_file(run, relative):
    if not _FILE.match(relative or ''):
        return ''
    root = abs_under_root(run.artifact_dir)
    if not root:
        return ''
    path = os.path.realpath(os.path.join(root, relative))
    if path != root and not path.startswith(root + os.sep):
        return ''
    if not os.path.isfile(path):
        return ''
    return path


def _remove_storage_file(project):
    if not project.storage_state:
        return
    path = abs_under_root(project.storage_state)
    if path and os.path.isfile(path):
        try:
            os.remove(path)
        except OSError:
            pass


def _page(request, queryset, serialize):
    count = queryset.count()
    pager = StandardPagination()

    class _Request:
        query_params = request.GET

    try:
        page = pager.paginate_queryset(queryset, _Request(), view=APIView())
    except NotFound:
        page = []
    payload = success_payload()
    payload['totalAccount'] = count
    payload['data'] = [serialize(row) for row in (page or [])]
    return JsonResponse(payload)


def _json_body(request):
    data = json.loads(request.body.decode('utf-8') if request.body else '{}')
    if not isinstance(data, dict):
        raise TypeError('object required')
    return data


def _prefetched(instance, name):
    return name in getattr(instance, '_prefetched_objects_cache', {})


def _ok(data):
    payload = success_payload()
    payload['data'] = data
    return JsonResponse(payload)


def _invalid(errors):
    payload = fail_payload()
    payload['message'] = errors[0]['message']
    payload['data'] = {'errors': errors}
    return JsonResponse(payload, status=400)


def _bad_body():
    return _fail('Invalid request body.', 400)


def _fail(message, status):
    payload = fail_payload()
    payload['message'] = message
    return JsonResponse(payload, status=status)
