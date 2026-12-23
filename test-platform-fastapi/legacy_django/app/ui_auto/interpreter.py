"""步骤解释器。不 import Playwright，也不 import Django。

作业镜像把本文件 COPY 进去，由 bench/ui/session.py 提供浏览器。
单测传入一个假 session 即可。

``${name}`` 的规则与 app/auto_api/template.py 相同：整个字符串是一个占位符时
保留原类型，否则转成字符串。
"""

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from urllib.parse import urljoin, urlparse

_VAR = re.compile(r'\$\{(\w+)\}')
_ONLY_VAR = re.compile(r'^\$\{(\w+)\}$')

RETRIED = {'click', 'fill', 'press', 'expect'}
HTTP_TIMEOUT = 30


class StepFailed(Exception):
    def __init__(self, error, expected='', actual=''):
        self.error = error
        self.expected = '' if expected is None else str(expected)
        self.actual = '' if actual is None else str(actual)
        super().__init__(error)


class EnvError(Exception):
    def __init__(self, error):
        self.error = error
        super().__init__(error)


class RenderError(Exception):
    def __init__(self, names):
        self.names = list(dict.fromkeys(names))
        super().__init__('未定义变量 ' + ', '.join(self.names))


def run(case, session, urlopen=None, monotonic=None):
    """执行一份 case.json。返回 result.json 的对象。"""
    import time
    clock = monotonic or time.monotonic
    started = clock()
    deadline = started + float(case.get('case_timeout_s') or 180)
    variables = dict(case.get('variables') or {})
    variables.setdefault('base_url', case.get('base_url') or '')
    secret_names = set(case.get('secret_names') or [])
    secret_values = [str(variables[name]) for name in secret_names if variables.get(name) not in (None, '')]
    stop_on_fail = case.get('stop_on_fail', True)
    results = []
    failed = False
    conclusion = 'passed'
    error = ''

    for step in case.get('steps') or []:
        if clock() > deadline:
            results.append(_row(step, 'failed', 0, error='case timeout'))
            return _finish(started, clock, 'env_failed', 'case timeout', results)
        if failed and stop_on_fail:
            results.append(_row(step, 'skipped', 0))
            continue
        session.last_extracts = {}
        session.last_screenshot = ''
        step_started = clock()
        try:
            flaky = _attempt(step.get('action'), lambda: _dispatch(
                step, session, variables, case, secret_values, urlopen,
            ))
        except EnvError as exc:
            shot = _snap(session, step.get('seq'))
            results.append(_row(
                step, 'failed', _ms(clock() - step_started),
                error=exc.error, screenshot=shot,
            ))
            return _finish(started, clock, 'env_failed', exc.error, results)
        except (StepFailed, RenderError) as exc:
            shot = _snap(session, step.get('seq'))
            expected = getattr(exc, 'expected', '')
            actual = getattr(exc, 'actual', '') or _safe_body(session)
            if isinstance(exc, RenderError):
                expected = ''
                actual = ''
            results.append(_row(
                step, 'failed', _ms(clock() - step_started),
                error=str(exc), expected=expected, actual=_redact(actual, secret_values),
                screenshot=shot,
            ))
            failed = True
            conclusion = 'failed'
            continue
        else:
            results.append(_row(
                step, 'passed', _ms(clock() - step_started),
                flaky=flaky,
                screenshot=getattr(session, 'last_screenshot', '') or '',
                extracts=_redact_extracts(getattr(session, 'last_extracts', {}) or {}, secret_names, secret_values),
            ))
    if failed:
        conclusion = 'failed'
    return _finish(started, clock, conclusion, error, results)


def path_has_login(current_url, login_path):
    """最终 URL 的 path 是否以 login_path 开头。login_path 为空时不算失效。"""
    if not login_path:
        return False
    path = urlparse(current_url or '').path or '/'
    prefix = login_path if str(login_path).startswith('/') else '/' + str(login_path)
    return path == prefix or path.startswith(prefix.rstrip('/') + '/') or path.startswith(prefix)


def _attempt(action, fn):
    try:
        fn()
        return False
    except StepFailed:
        if action not in RETRIED:
            raise
        fn()
        return True


def _dispatch(step, session, variables, case, secret_values, urlopen):
    action = step.get('action')
    spec = step.get('spec') or {}
    if action == 'goto':
        _goto(session, case.get('base_url') or '', spec, variables)
    elif action == 'click':
        session.click(_render(spec.get('locator'), variables))
    elif action == 'fill':
        value = _render(spec.get('value'), variables)
        session.fill(_render(spec.get('locator'), variables), '' if value is None else str(value))
    elif action == 'press':
        session.press(_render(spec.get('locator'), variables), spec.get('key') or '')
    elif action == 'expect':
        _expect(session, spec, variables)
    elif action == 'http':
        session.last_extracts = _http(spec, variables, secret_values, urlopen)
    elif action == 'screenshot':
        session.last_screenshot = session.screenshot(step.get('seq'))
    else:
        raise StepFailed(f'unsupported action {action}')


def _goto(session, base_url, spec, variables):
    raw = _render(spec.get('path') or '', variables)
    if not isinstance(raw, str):
        raw = str(raw)
    if raw.startswith(('http://', 'https://')):
        if urlparse(raw).netloc != urlparse(base_url).netloc:
            raise StepFailed('url host mismatch')
        url = raw
    else:
        # 以 / 开头的 path 会按 URL 标准替换掉 base 的路径，与 urljoin 一致。
        url = urljoin(base_url.rstrip('/') + '/', raw)
    try:
        session.goto(url)
    except EnvError:
        raise
    except Exception as exc:
        text = str(exc)
        if 'net::ERR_' in text:
            raise EnvError(text) from exc
        raise


def _expect(session, spec, variables):
    kind = spec.get('kind')
    if kind == 'url':
        session.expect_url(str(_render(spec.get('url') or '', variables)))
    elif kind == 'text':
        text = _render(spec.get('text') or '', variables)
        session.expect_text('' if text is None else str(text), bool(spec.get('exact', True)))
    elif kind == 'visible':
        session.expect_visible(_render(spec.get('locator'), variables))
    elif kind == 'hidden':
        session.expect_hidden(_render(spec.get('locator'), variables))
    else:
        raise StepFailed(f'unsupported expect {kind}')


def _http(spec, variables, secret_values, urlopen):
    rendered = _render(spec, variables)
    method = str(rendered.get('method') or 'GET').upper()
    url = str(rendered.get('url') or '')
    parsed = urlparse(url)
    if parsed.scheme not in ('http', 'https'):
        raise StepFailed('http url 必须是 http 或 https')
    query = rendered.get('query') or {}
    if query:
        url = url + ('&' if '?' in url else '?') + urllib.parse.urlencode(query, doseq=True)
    headers = {str(key): '' if value is None else str(value) for key, value in (rendered.get('headers') or {}).items()}
    body = rendered.get('body')
    data = None
    if body is not None and method != 'GET':
        if isinstance(body, (dict, list)):
            data = json.dumps(body, ensure_ascii=False).encode('utf-8')
            headers.setdefault('Content-Type', 'application/json')
        else:
            data = str(body).encode('utf-8')
    opener = urlopen or urllib.request.urlopen
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with opener(request, timeout=HTTP_TIMEOUT) as response:
            status = getattr(response, 'status', None) or response.getcode()
            raw = response.read(20000)
    except urllib.error.HTTPError as exc:
        status = exc.code
        raw = exc.read(20000)
    except Exception as exc:
        raise StepFailed(str(exc)) from exc
    text = raw.decode('utf-8', errors='replace') if isinstance(raw, bytes) else str(raw or '')
    try:
        payload = json.loads(text) if text else None
    except (TypeError, ValueError):
        payload = None
    for item in rendered.get('assertions') or []:
        kind = (item.get('type') or '').lower()
        if kind == 'status':
            expect = item.get('expect', 200)
            try:
                expect = int(expect)
            except (TypeError, ValueError):
                expect = 200
            if status != expect:
                raise StepFailed('status', expected=expect, actual=status)
        elif kind == 'json':
            actual = lookup_path(payload, item.get('path') or '')
            expect = item.get('expect')
            if not _match_expect(actual, expect):
                raise StepFailed('json', expected=expect, actual=actual)
    values = {}
    for item in rendered.get('extracts') or []:
        name = item.get('as') or item.get('name')
        if not name:
            continue
        actual = lookup_path(payload, item.get('path') or '')
        if actual is None:
            raise StepFailed(f'提取 {name} 失败：{item.get("path") or "(root)"} 不存在')
        values[name] = actual
        variables[name] = actual
    return values


def lookup_path(body, key):
    """点路径取值。规则与 app/auto_api/assertions.lookup_path 相同。"""
    if isinstance(body, dict) and key in body:
        return body[key]
    current = body
    for part in str(key).split('.'):
        if isinstance(current, dict) and part in current:
            current = current[part]
            continue
        if isinstance(current, (list, tuple)) and part.isdigit():
            index = int(part)
            if 0 <= index < len(current):
                current = current[index]
                continue
        return None
    return current


def _match_expect(actual, expect):
    if expect == '*':
        return actual is not None
    if isinstance(expect, list):
        return str(actual) in [str(item) for item in expect]
    return str(actual) == str(expect)


def _render(value, variables):
    variables = variables or {}
    if isinstance(value, str):
        return _render_string(value, variables)
    if isinstance(value, dict):
        return {key: _render(item, variables) for key, item in value.items()}
    if isinstance(value, list):
        return [_render(item, variables) for item in value]
    return value


def _render_string(value, variables):
    only = _ONLY_VAR.match(value.strip())
    if only:
        name = only.group(1)
        if name not in variables:
            raise RenderError([name])
        return variables[name]
    missing = [name for name in _VAR.findall(value) if name not in variables]
    if missing:
        raise RenderError(missing)

    def repl(match):
        resolved = variables[match.group(1)]
        if resolved is None:
            return ''
        return str(resolved)

    return _VAR.sub(repl, value)


def _snap(session, seq):
    try:
        return session.screenshot(seq) or ''
    except Exception:
        return ''


def _safe_body(session):
    try:
        return session.body_text() or ''
    except Exception:
        return ''


def _redact(text, secret_values):
    rendered = '' if text is None else str(text)
    for secret in secret_values:
        if secret:
            rendered = rendered.replace(secret, '***')
    return rendered[:2000]


def _redact_extracts(values, secret_names, secret_values):
    redacted = {}
    secret_set = set(secret_values)
    for key, value in (values or {}).items():
        if key in secret_names or (isinstance(value, str) and value in secret_set):
            redacted[key] = '***'
        else:
            redacted[key] = value
    return redacted


def _row(step, status, duration_ms, error='', expected='', actual='', flaky=False, screenshot='', extracts=None):
    return {
        'seq': step.get('seq'),
        'name': step.get('name') or '',
        'action': step.get('action') or '',
        'status': status,
        'duration_ms': duration_ms,
        'expected': '' if expected is None else str(expected),
        'actual': '' if actual is None else str(actual),
        'error': error or '',
        'flaky': bool(flaky),
        'screenshot': screenshot or '',
        'extracts': extracts or {},
    }


def _finish(started, clock, conclusion, error, steps):
    return {
        'version': 1,
        'conclusion': conclusion,
        'duration_ms': _ms(clock() - started),
        'error': error or '',
        'steps': steps,
    }


def _ms(seconds):
    return int(seconds * 1000)
