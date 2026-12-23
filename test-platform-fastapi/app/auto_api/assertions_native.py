"""Django-free assertion and extract helpers.

This is the native counterpart of app.auto_api.assertions. Status, JSON and
read-only DB assertions keep the same result shape as the original runner.
"""
from __future__ import annotations

import json
import logging
import re

from sqlalchemy import text

from app.auto_api.template import RenderError, render_value
from app.native_db import SessionLocal

logger = logging.getLogger(__name__)

_COMMENT_BLOCK = re.compile(r'/\*.*?\*/', re.S)
_COMMENT_LINE = re.compile(r'--.*?$', re.M)
_NAMED_PARAM = re.compile(r'%\((\w+)\)s')
_RESPONSE_REF = re.compile(r'^\$response(?:\.(.+))?$')


def lookup_path(body, key):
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


def from_legacy(assertion=200, assertion_data=None):
    items = [{'type': 'status', 'expect': int(assertion or 200)}]
    if assertion_data:
        raw = str(assertion_data).strip()
        if raw:
            try:
                path, expect = raw.split(':', 1)
            except ValueError:
                items.append({'type': 'json', 'path': raw, 'expect': '*'})
            else:
                if ',' in expect:
                    expect = [item.strip() for item in expect.split(',') if item.strip()]
                items.append({'type': 'json', 'path': path, 'expect': expect})
    return items


def normalize_assertions(assertions=None, assertion=200, assertion_data=None):
    parsed = assertions
    if isinstance(parsed, str) and parsed.strip():
        try:
            parsed = json.loads(parsed)
        except (TypeError, ValueError):
            parsed = None
    if isinstance(parsed, dict):
        parsed = [parsed]
    if isinstance(parsed, list) and parsed:
        return parsed
    return from_legacy(assertion, assertion_data)


def sync_legacy_fields(assertions):
    status = 200
    assertion_data = None
    for item in assertions or []:
        if not isinstance(item, dict):
            continue
        if item.get('type') == 'status' and item.get('expect') is not None:
            try:
                status = int(item['expect'])
            except (TypeError, ValueError):
                status = 200
        elif item.get('type') == 'json' and assertion_data is None and item.get('path'):
            expect = item.get('expect')
            if isinstance(expect, list):
                expect = ','.join(str(v) for v in expect)
            elif expect is None:
                expect = '*'
            assertion_data = f'{item["path"]}:{expect}'
    return status, assertion_data


def resolve_response_ref(value, response_json):
    if not isinstance(value, str):
        return value
    match = _RESPONSE_REF.match(value.strip())
    if not match:
        return value
    path = match.group(1)
    if not path:
        return response_json
    return lookup_path(response_json, path)


def item_spec(item):
    return {
        key: value
        for key, value in (item or {}).items()
        if key not in (
            'id', 'seq', 'type', 'conn', 'passed', 'actual', 'message',
            'last_passed', 'last_actual', 'last_message',
            'extracts', 'name', 'host', 'uri', 'method', 'headers', 'query', 'body',
        )
    }


def row_to_item(row):
    spec = {}
    raw = row.get('spec') if isinstance(row, dict) else getattr(row, 'spec', None)
    if raw:
        try:
            spec = json.loads(raw)
        except (TypeError, ValueError):
            spec = {}
    if not isinstance(spec, dict):
        spec = {}
    item = {
        'id': row.get('id') if isinstance(row, dict) else row.id,
        'seq': row.get('seq') if isinstance(row, dict) else row.seq,
        'type': row.get('type') if isinstance(row, dict) else row.type,
    }
    item.update(spec)
    item.pop('conn', None)
    return item


def _seq_of(item, fallback):
    if isinstance(item, dict) and item.get('seq') is not None:
        try:
            return int(item['seq'])
        except (TypeError, ValueError):
            return fallback
    return fallback


def _skipped_result(item, seq, failed_step):
    result = {
        'type': (item.get('type') if isinstance(item, dict) else 'unknown') or 'unknown',
        'seq': seq,
        'skipped': True,
        'passed': False,
        'message': f'skipped after step {failed_step} failed',
    }
    if isinstance(item, dict) and item.get('id') is not None:
        result['id'] = item['id']
    return result


def normalize_extracts(raw):
    parsed = raw
    if isinstance(parsed, str) and parsed.strip():
        try:
            parsed = json.loads(parsed)
        except (TypeError, ValueError):
            parsed = None
    if isinstance(parsed, dict):
        parsed = [parsed]
    items = []
    if not isinstance(parsed, list):
        return items
    for item in parsed:
        if not isinstance(item, dict):
            continue
        name = item.get('as') or item.get('name')
        path = item.get('path')
        if not name or path is None or path == '':
            continue
        items.append({'as': str(name), 'path': str(path)})
    return items


def apply_extracts(extracts, response_json):
    values = {}
    errors = []
    for item in extracts or []:
        name = item.get('as') or item.get('name')
        path = item.get('path') or ''
        if not name:
            continue
        actual = lookup_path(response_json, path) if path else response_json
        if actual is None:
            errors.append(f'提取 {name} 失败：{path or "(root)"} 不存在')
            continue
        values[name] = actual
    return values, errors


def evaluate(assertions, status_code, response_json, stop_on_fail=False, variables=None):
    results = []
    passed_all = True
    failed_step = None
    items = list(assertions or [])
    for index, item in enumerate(items):
        seq = _seq_of(item, index + 1)
        if not isinstance(item, dict):
            result = {'type': 'unknown', 'passed': False, 'message': 'assertion must be an object'}
        else:
            kind = (item.get('type') or '').lower()
            if kind == 'status':
                result = _eval_status(item, status_code)
            elif kind == 'json':
                result = _eval_json(item, response_json)
            elif kind == 'db':
                result = _eval_db(item, response_json, variables=variables)
            else:
                result = {'type': kind or 'unknown', 'passed': False, 'message': f'unsupported type: {kind}'}
            if item.get('id') is not None:
                result['id'] = item['id']
        result['seq'] = seq
        result['skipped'] = False
        results.append(result)
        if result.get('passed'):
            continue
        passed_all = False
        if failed_step is None:
            failed_step = seq
        if stop_on_fail:
            for rest_index, rest in enumerate(items[index + 1:], start=index + 2):
                results.append(_skipped_result(rest, _seq_of(rest, rest_index), failed_step))
            break
    return passed_all, results, failed_step


def _eval_status(item, status_code):
    expect = item.get('expect', 200)
    try:
        expect = int(expect)
    except (TypeError, ValueError):
        expect = 200
    return {
        'type': 'status',
        'passed': status_code == expect,
        'expect': expect,
        'actual': status_code,
    }


def _eval_json(item, response_json):
    path = item.get('path') or ''
    expect = item.get('expect')
    actual = lookup_path(response_json, path) if path else response_json
    return {
        'type': 'json',
        'path': path,
        'passed': _match_expect(actual, expect),
        'expect': expect,
        'actual': actual,
    }


def _match_expect(actual, expect):
    if expect == '*':
        return actual is not None
    if isinstance(expect, list):
        return str(actual) in [str(item) for item in expect]
    return str(actual) == str(expect)


def _eval_db(item, response_json, variables=None):
    sql = (item.get('sql') or '').strip()
    params = item.get('params')
    if params is None:
        params = {}
    expect = item.get('expect') or {'exists': True}
    result = {
        'type': 'db',
        'expect': expect,
        'passed': False,
    }
    illegal = _illegal_assert_sql(sql)
    if illegal:
        result['message'] = illegal
        return result
    if not isinstance(params, dict):
        result['message'] = 'params must be an object'
        return result

    try:
        rendered = render_value(params, variables or {})
    except RenderError as exc:
        result['message'] = str(exc)
        return result
    if not isinstance(rendered, dict):
        result['message'] = 'params must be an object'
        return result
    bound = {key: resolve_response_ref(value, response_json) for key, value in rendered.items()}
    try:
        rows = _query_platform_db(sql, bound)
    except Exception as exc:
        logger.warning('DB assertion failed: %s', exc)
        result['message'] = str(exc)
        return result

    exists = bool(rows)
    actual = {'exists': exists, 'rows': rows}
    result['actual'] = actual
    if bool(expect.get('exists', True)) != exists:
        result['message'] = 'no rows' if expect.get('exists', True) else 'rows found'
        return result
    path = expect.get('path')
    if path is not None and 'eq' in expect:
        value = lookup_path(rows, path)
        result['actual']['value'] = value
        if str(value) != str(expect['eq']):
            result['message'] = 'value mismatch'
            return result
    result['passed'] = True
    return result


def _strip_sql(sql):
    cleaned = _COMMENT_BLOCK.sub('', sql or '')
    cleaned = _COMMENT_LINE.sub('', cleaned)
    return cleaned.strip().rstrip(';').strip()


def _illegal_assert_sql(sql):
    cleaned = _strip_sql(sql)
    if not cleaned or ';' in cleaned:
        return 'only a single SELECT with a WHERE clause is allowed'
    if not cleaned.upper().startswith('SELECT'):
        return 'only a single SELECT with a WHERE clause is allowed'
    if not re.search(r'\bWHERE\b', cleaned, re.I):
        return 'SQL must include a WHERE clause'
    after_where = re.split(r'\bWHERE\b', cleaned, maxsplit=1, flags=re.I)[1].strip()
    if not after_where:
        return 'SQL must include a WHERE clause'
    return None


def _query_platform_db(sql, params, limit=50):
    converted = _NAMED_PARAM.sub(lambda match: f':{match.group(1)}', sql)
    with SessionLocal() as db:
        rows = db.execute(text(converted), params or {}).mappings().fetchmany(limit)
        return [dict(row) for row in rows]
