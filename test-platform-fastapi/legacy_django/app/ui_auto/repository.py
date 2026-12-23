"""用例整单保存。步骤在同一个事务里先删后插。"""

from django.db import IntegrityError, transaction

from app.auto_api.json_util import dumps_json
from app.models import UiCase, UiStep


class DuplicateName(Exception):
    pass


def normalize_base_url(value):
    return (value or '').strip().rstrip('/')


def apply_project_fields(project, data, partial):
    if not partial or 'name' in data:
        project.name = (data.get('name') or '').strip()
    if not partial or 'base_url' in data:
        project.base_url = normalize_base_url(data.get('base_url'))
    if 'browser' in data or not partial:
        project.browser = data.get('browser') or 'chromium'
    if 'viewport_width' in data or not partial:
        project.viewport_width = data.get('viewport_width') or 1440
    if 'viewport_height' in data or not partial:
        project.viewport_height = data.get('viewport_height') or 900
    if 'login_path' in data or not partial:
        project.login_path = data.get('login_path') or ''
    if 'headless' in data:
        project.headless = data['headless']
    if 'action_timeout_ms' in data or not partial:
        project.action_timeout_ms = data.get('action_timeout_ms') or 30000
    if 'case_timeout_s' in data or not partial:
        project.case_timeout_s = data.get('case_timeout_s') or 180


def save_project(project, data, partial=False):
    apply_project_fields(project, data, partial)
    try:
        project.save()
    except IntegrityError as exc:
        raise DuplicateName() from exc
    return project


@transaction.atomic
def save_case(case, data):
    case.name = (data.get('name') or '').strip()
    case.group = data.get('group') or ''
    case.browser = data.get('browser') or ''
    case.project_id = data.get('project_id')
    if 'stop_on_fail' in data:
        case.stop_on_fail = bool(data['stop_on_fail'])
    try:
        case.save()
    except IntegrityError as exc:
        raise DuplicateName() from exc
    case.steps.all().delete()
    rows = []
    for step in sorted(data.get('steps') or [], key=lambda item: item.get('seq') or 0):
        rows.append(UiStep(
            case=case,
            seq=step['seq'],
            name=(step.get('name') or '')[:100],
            action=step['action'],
            spec=dumps_json(step.get('spec') or {}),
        ))
    UiStep.objects.bulk_create(rows)
    return case


def empty_case(team, project):
    return UiCase(team=team, project=project, status='init')
