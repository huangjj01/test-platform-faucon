"""保存前的静态检查。不访问数据库、不打开浏览器。

返回 ``[{path, message}]``。变量只能引用密钥名、``base_url``，
以及前面 http 步骤已经声明的 extracts。
"""

import re
from urllib.parse import urlparse

_VAR = re.compile(r'\$\{(\w+)\}')
_SECRET_NAME = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')
_SCREENSHOT_NAME = re.compile(r'^[A-Za-z0-9_-]{0,40}$')
_KEY = re.compile(r'^[A-Za-z0-9+]+$')

ACTIONS = ('goto', 'click', 'fill', 'press', 'expect', 'http', 'screenshot')
HTTP_METHODS = ('GET', 'POST', 'PUT', 'PATCH', 'DELETE')
EXPECT_KINDS = ('url', 'text', 'visible', 'hidden')

_ACTION_KEYS = {
    'goto': {'path'},
    'click': {'locator'},
    'fill': {'locator', 'value'},
    'press': {'locator', 'key'},
    'screenshot': {'name'},
    'http': {'method', 'url', 'headers', 'query', 'body', 'assertions', 'extracts'},
}


def validate_project_payload(data, partial=False):
    """检查项目字段。partial 为真时只检查出现的键。"""
    errors = []
    if not isinstance(data, dict):
        return [{'path': '', 'message': '请求体必须是对象'}]
    if not partial or 'name' in data:
        name = data.get('name')
        if not isinstance(name, str) or not name.strip():
            errors.append({'path': 'name', 'message': 'name 不能为空'})
        elif len(name.strip()) > 64:
            errors.append({'path': 'name', 'message': 'name 最长 64'})
    if not partial or 'base_url' in data:
        errors.extend(_check_base_url(data.get('base_url')))
    if not partial or 'browser' in data:
        browser = data.get('browser', 'chromium')
        if browser not in (None, '', 'chromium'):
            errors.append({'path': 'browser', 'message': '首期只支持 chromium'})
    if not partial or 'viewport_width' in data or 'viewport_height' in data:
        errors.extend(_check_viewport(data, partial))
    if not partial or 'login_path' in data:
        login_path = data.get('login_path', '')
        if login_path not in (None, '') and (
            not isinstance(login_path, str) or not login_path.startswith('/')
        ):
            errors.append({'path': 'login_path', 'message': 'login_path 必须以 / 开头'})
    if not partial or 'headless' in data:
        if 'headless' in data and not isinstance(data.get('headless'), bool):
            errors.append({'path': 'headless', 'message': 'headless 必须是布尔值'})
    if not partial or 'action_timeout_ms' in data:
        errors.extend(_check_int(
            data.get('action_timeout_ms', 30000 if not partial else None),
            'action_timeout_ms', 1000, 120000, skip_missing=partial and 'action_timeout_ms' not in data,
        ))
    if not partial or 'case_timeout_s' in data:
        errors.extend(_check_int(
            data.get('case_timeout_s', 180 if not partial else None),
            'case_timeout_s', 30, 900, skip_missing=partial and 'case_timeout_s' not in data,
        ))
    return errors


def validate_secret_name(name):
    if not isinstance(name, str) or not _SECRET_NAME.match(name):
        return [{'path': 'name', 'message': '密钥名只允许字母、数字和下划线，且不能以数字开头'}]
    return []


def validate_case_payload(data, secret_names, base_url=''):
    """检查一份用例请求体。secret_names 是项目里已有的密钥名。"""
    errors = []
    if not isinstance(data, dict):
        return [{'path': '', 'message': '请求体必须是对象'}]
    name = data.get('name')
    if not isinstance(name, str) or not name.strip():
        errors.append({'path': 'name', 'message': 'name 不能为空'})
    elif len(name) > 100:
        errors.append({'path': 'name', 'message': 'name 最长 100'})
    if 'group' not in data or not isinstance(data.get('group'), str):
        errors.append({'path': 'group', 'message': 'group 必须是字符串'})
    elif len(data.get('group') or '') > 100:
        errors.append({'path': 'group', 'message': 'group 最长 100'})
    if data.get('project_id') in (None, ''):
        errors.append({'path': 'project_id', 'message': 'project_id 不能为空'})
    browser = data.get('browser', '')
    if browser not in (None, '', 'chromium'):
        errors.append({'path': 'browser', 'message': '首期只支持 chromium'})
    if 'stop_on_fail' in data and not isinstance(data.get('stop_on_fail'), bool):
        errors.append({'path': 'stop_on_fail', 'message': 'stop_on_fail 必须是布尔值'})

    steps = data.get('steps')
    if not isinstance(steps, list) or not steps:
        errors.append({'path': 'steps', 'message': '至少需要一个步骤'})
        return errors
    if len(steps) > 50:
        errors.append({'path': 'steps', 'message': '最多 50 步'})

    available = set(secret_names or [])
    available.add('base_url')
    seqs = []
    for index, step in enumerate(steps):
        prefix = f'steps[{index}]'
        if not isinstance(step, dict):
            errors.append({'path': prefix, 'message': '步骤必须是对象'})
            continue
        seq = step.get('seq')
        if not isinstance(seq, int) or isinstance(seq, bool) or seq < 1:
            errors.append({'path': f'{prefix}.seq', 'message': 'seq 必须是从 1 开始的整数'})
        else:
            seqs.append(seq)
        action = step.get('action')
        if action not in ACTIONS:
            errors.append({'path': f'{prefix}.action', 'message': '不支持的 action'})
            continue
        spec = step.get('spec')
        if not isinstance(spec, dict):
            errors.append({'path': f'{prefix}.spec', 'message': 'spec 必须是对象'})
            continue
        errors.extend(_check_spec(prefix, action, spec, base_url))
        for var_name in _collect_vars(spec):
            if var_name not in available:
                errors.append({
                    'path': f'{prefix}.spec',
                    'message': f'未定义变量 ${{{var_name}}}',
                })
        if action == 'http':
            for item in spec.get('extracts') or []:
                if not isinstance(item, dict):
                    continue
                extract_name = item.get('as') or item.get('name')
                if extract_name and extract_name in (secret_names or []):
                    errors.append({
                        'path': f'{prefix}.spec.extracts',
                        'message': f'提取名 {extract_name} 与密钥重名',
                    })
                if extract_name:
                    available.add(str(extract_name))
    if seqs and sorted(seqs) != list(range(1, len(steps) + 1)):
        errors.append({'path': 'steps', 'message': 'seq 必须是 1 到 n 连续'})
    return errors


def _check_base_url(value):
    if not isinstance(value, str) or not value.strip():
        return [{'path': 'base_url', 'message': 'base_url 不能为空'}]
    parsed = urlparse(value.strip())
    if parsed.scheme not in ('http', 'https') or not parsed.netloc:
        return [{'path': 'base_url', 'message': 'base_url 必须是 http 或 https'}]
    return []


def _check_viewport(data, partial):
    errors = []
    width = data.get('viewport_width', None if partial else 1440)
    height = data.get('viewport_height', None if partial else 900)
    if width is not None or not partial:
        if not _in_range(width, 320, 1920):
            errors.append({'path': 'viewport_width', 'message': 'viewport_width 范围 320–1920'})
    if height is not None or not partial:
        if not _in_range(height, 480, 1200):
            errors.append({'path': 'viewport_height', 'message': 'viewport_height 范围 480–1200'})
    return errors


def _in_range(value, low, high):
    if isinstance(value, bool) or not isinstance(value, int):
        return False
    return low <= value <= high


def _check_int(value, path, low, high, skip_missing=False):
    if skip_missing or value is None:
        return []
    if isinstance(value, bool) or not isinstance(value, int) or not (low <= value <= high):
        return [{'path': path, 'message': f'{path} 范围 {low}–{high}'}]
    return []


def _check_spec(prefix, action, spec, base_url):
    errors = []
    path = f'{prefix}.spec'
    if action == 'expect':
        return _check_expect(path, spec)
    allowed = _ACTION_KEYS[action]
    extra = set(spec) - allowed
    if extra:
        errors.append({'path': path, 'message': 'spec 含有不支持的字段 ' + ', '.join(sorted(extra))})
    if action == 'goto':
        raw = spec.get('path')
        if not isinstance(raw, str) or not raw:
            errors.append({'path': f'{path}.path', 'message': 'path 不能为空'})
        elif raw.startswith(('http://', 'https://') ) and base_url:
            if urlparse(raw).netloc != urlparse(base_url).netloc:
                errors.append({'path': f'{path}.path', 'message': '绝对地址的 host 必须与 base_url 相同'})
    elif action in ('click', 'fill', 'press'):
        errors.extend(_check_locator(f'{path}.locator', spec.get('locator')))
        if action == 'fill' and 'value' not in spec:
            errors.append({'path': f'{path}.value', 'message': 'value 不能省略'})
        elif action == 'fill' and not isinstance(spec.get('value'), str):
            errors.append({'path': f'{path}.value', 'message': 'value 必须是字符串'})
        if action == 'press' and (
            not isinstance(spec.get('key'), str) or not _KEY.match(spec.get('key') or '')
        ):
            errors.append({'path': f'{path}.key', 'message': 'key 只允许字母、数字和加号'})
    elif action == 'screenshot':
        name = spec.get('name', '')
        if not isinstance(name, str) or not _SCREENSHOT_NAME.match(name):
            errors.append({'path': f'{path}.name', 'message': 'name 只允许字母、数字、下划线和中划线'})
    elif action == 'http':
        errors.extend(_check_http(path, spec))
    return errors


def _check_expect(path, spec):
    errors = []
    allowed = {'kind', 'url', 'text', 'exact', 'locator'}
    extra = set(spec) - allowed
    if extra:
        errors.append({'path': path, 'message': 'spec 含有不支持的字段 ' + ', '.join(sorted(extra))})
    kind = spec.get('kind')
    if kind not in EXPECT_KINDS:
        errors.append({'path': f'{path}.kind', 'message': 'kind 必须是 url、text、visible 或 hidden'})
        return errors
    if kind == 'url' and (not isinstance(spec.get('url'), str) or not spec.get('url')):
        errors.append({'path': f'{path}.url', 'message': 'url 不能为空'})
    if kind == 'text':
        if not isinstance(spec.get('text'), str) or spec.get('text') == '':
            errors.append({'path': f'{path}.text', 'message': 'text 不能为空'})
        if 'exact' in spec and not isinstance(spec.get('exact'), bool):
            errors.append({'path': f'{path}.exact', 'message': 'exact 必须是布尔值'})
    if kind in ('visible', 'hidden'):
        errors.extend(_check_locator(f'{path}.locator', spec.get('locator')))
    return errors


def _check_locator(path, locator):
    if not isinstance(locator, dict):
        return [{'path': path, 'message': 'locator 必须是对象'}]
    by = locator.get('by')
    if by == 'role':
        if not locator.get('role') or not isinstance(locator.get('name'), str) or not locator.get('name'):
            return [{'path': path, 'message': 'role 定位器需要 role 和 name'}]
        return []
    if by in ('testid', 'text', 'css'):
        value = locator.get('value')
        if not isinstance(value, str) or not value.strip():
            return [{'path': path, 'message': 'locator.value 不能为空'}]
        if by == 'css' and 'javascript:' in value.lower():
            return [{'path': path, 'message': 'css 定位器不能包含 javascript:'}]
        return []
    return [{'path': path, 'message': 'locator.by 必须是 testid、role、text 或 css'}]


def _check_http(path, spec):
    errors = []
    method = spec.get('method')
    if not isinstance(method, str) or method.upper() not in HTTP_METHODS:
        errors.append({'path': f'{path}.method', 'message': 'method 必须是 GET、POST、PUT、PATCH 或 DELETE'})
    if not isinstance(spec.get('url'), str) or not spec.get('url'):
        errors.append({'path': f'{path}.url', 'message': 'url 不能为空'})
    if 'headers' in spec and not isinstance(spec.get('headers'), dict):
        errors.append({'path': f'{path}.headers', 'message': 'headers 必须是对象'})
    if 'query' in spec and not isinstance(spec.get('query'), dict):
        errors.append({'path': f'{path}.query', 'message': 'query 必须是对象'})
    assertions = spec.get('assertions') or []
    if not isinstance(assertions, list):
        errors.append({'path': f'{path}.assertions', 'message': 'assertions 必须是数组'})
    else:
        for index, item in enumerate(assertions):
            if not isinstance(item, dict) or item.get('type') not in ('status', 'json'):
                errors.append({
                    'path': f'{path}.assertions[{index}]',
                    'message': '断言类型只支持 status 和 json',
                })
    extracts = spec.get('extracts') or []
    if not isinstance(extracts, list):
        errors.append({'path': f'{path}.extracts', 'message': 'extracts 必须是数组'})
    else:
        for index, item in enumerate(extracts):
            if not isinstance(item, dict) or not (item.get('as') or item.get('name')) or not item.get('path'):
                errors.append({
                    'path': f'{path}.extracts[{index}]',
                    'message': 'extract 需要 as 和 path',
                })
    return errors


def _collect_vars(value):
    found = []
    if isinstance(value, str):
        found.extend(_VAR.findall(value))
    elif isinstance(value, dict):
        for item in value.values():
            found.extend(_collect_vars(item))
    elif isinstance(value, list):
        for item in value:
            found.extend(_collect_vars(item))
    return found
