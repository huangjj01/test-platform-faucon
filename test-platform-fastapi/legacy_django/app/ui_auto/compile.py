"""把库里的用例收成 worker 能读的 case.json。此时才读密钥。"""

from app.auto_api.json_util import parse_maybe_json


def compile_case(case):
    project = case.project
    secrets = {row.name: row.value for row in project.secrets.all()}
    browser = case.browser or project.browser or 'chromium'
    steps = []
    for step in case.steps.all():
        steps.append({
            'seq': step.seq,
            'name': step.name,
            'action': step.action,
            'spec': parse_maybe_json(step.spec, {}),
        })
    return {
        'base_url': project.base_url,
        'browser': browser,
        'headless': project.headless,
        'viewport': {
            'width': project.viewport_width,
            'height': project.viewport_height,
        },
        'action_timeout_ms': project.action_timeout_ms,
        'case_timeout_s': project.case_timeout_s,
        'stop_on_fail': case.stop_on_fail,
        'login_path': project.login_path or '',
        'secret_names': sorted(secrets),
        'variables': dict(secrets, base_url=project.base_url),
        'steps': steps,
    }
