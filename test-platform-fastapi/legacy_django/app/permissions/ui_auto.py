"""UI 用例的团队隔离。角色判断复用接口自动化，查询换成 UI 表。"""

from django.http import JsonResponse

from app.models import UiCase, UiProject, UiRun
from app.permissions.auto_api import (
    CaseNotFound,
    can_execute_direct,
    can_mutate_cases,
    can_view_cases,
    case_not_found_response,
    is_platform_admin,
    permission_denied_response,
    profile_not_configured_response,
    require_profile,
    resolve_team_for_write,
)
from app.views.responses import fail_payload


class RunNotFound(Exception):
    pass


def projects_queryset(user):
    if is_platform_admin(user):
        return UiProject.objects.all()
    profile = require_profile(user)
    return UiProject.objects.filter(team_id=profile.team_id)


def cases_queryset(user):
    if is_platform_admin(user):
        return UiCase.objects.all()
    profile = require_profile(user)
    return UiCase.objects.filter(team_id=profile.team_id)


def get_project(user, project_id):
    row = projects_queryset(user).filter(id=project_id).first()
    if row is None:
        raise CaseNotFound(project_id)
    return row


def get_case(user, case_id):
    row = cases_queryset(user).select_related('project', 'last_run').filter(id=case_id).first()
    if row is None:
        raise CaseNotFound(case_id)
    return row


def get_run(user, run_id):
    row = UiRun.objects.filter(id=run_id).first()
    if row is None:
        raise RunNotFound(run_id)
    if not is_platform_admin(user):
        profile = require_profile(user)
        if row.team_id != profile.team_id:
            raise RunNotFound(run_id)
    return row


def project_not_found_response():
    payload = fail_payload()
    payload['message'] = 'Project not found.'
    return JsonResponse(payload, status=404)


def run_not_found_response():
    payload = fail_payload()
    payload['message'] = 'Run not found.'
    return JsonResponse(payload, status=404)


def conflict(message):
    payload = fail_payload()
    payload['message'] = message
    return JsonResponse(payload, status=409)
