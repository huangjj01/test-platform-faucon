"""用例的读写。执行器和视图都通过这里碰步骤、断言，不直接拼查询。

存储是双轨的，读的时候按这个优先级：

1. AutoApiStep + AutoApiAssertion 行（当前结构）
2. 没有步骤行时，用用例头上的 host/uri/headers 合成一个虚拟步骤（``_synthetic_step``）
3. 断言行也没有时，用 assertion / assertion_data 这两个旧字段还原（``from_legacy``）

写的时候反过来：``replace_steps`` / ``replace_as_single`` 会删掉旧步骤再整批重建，
并把第一步的请求信息抄回用例头，让列表接口不 join 也能展示 URL。
"""

import json

from django.forms import model_to_dict

from app.auto_api.assertions import (
    from_legacy,
    item_spec,
    normalize_assertions,
    normalize_extracts,
    row_to_item,
)
from app.auto_api.json_util import dumps_json, parse_maybe_json
from app.models import AutoApiAssertion, AutoApiInfo, AutoApiStep


def _as_text(value):
    if value is None:
        return ''
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


class CaseRepository:
    @staticmethod
    def update_result(case, status=None, last_response=None):
        """回写最近一次执行结果。dict/list 会先序列化成 JSON 文本。"""
        obj = case
        if status is not None:
            obj.status = status
        if last_response is not None:
            if isinstance(last_response, (dict, list)):
                obj.last_response = dumps_json(last_response)
            else:
                obj.last_response = last_response
        obj.save(update_fields=['status', 'last_response', 'updated_time'])

    @staticmethod
    def list_by_group(group, team_id=None):
        results = AutoApiInfo.objects.filter(group=group)
        if team_id is not None:
            results = results.filter(team_id=team_id)
        results = results.order_by('create_time')
        return [model_to_dict(record) for record in results]

    @staticmethod
    def get_by_name(name, team_id=None):
        results = AutoApiInfo.objects.filter(name=name)
        if team_id is not None:
            results = results.filter(team_id=team_id)
        return [model_to_dict(record) for record in results]

    @staticmethod
    def replace_assertions(case, items):
        """只替换第 1 步的断言，并保证第 1 步存在（用用例头的请求信息补齐）。"""
        step = _ensure_step_one(case)
        return _replace_step_assertions(case, step, items)

    @staticmethod
    def replace_as_single(case, assertions):
        """把用例收成单步：清空全部步骤，用用例头重建 seq=1。"""
        case.steps.all().delete()
        step = _create_step(case, {
            'seq': 1,
            'name': '',
            'host': case.host,
            'uri': case.uri,
            'method': case.method,
            'headers': case.headers,
            'query': case.query,
            'body': case.body,
            'extracts': [],
        })
        _replace_step_assertions(case, step, assertions)

    @staticmethod
    def replace_steps(case, steps):
        """用请求体里的步骤整体替换。seq 按数组顺序从 1 重排，忽略调用方自带的 seq。

        非 dict 的元素直接跳过。写完后把第一步同步回用例头。
        """
        case.steps.all().delete()
        created = []
        for seq, spec in enumerate(steps or [], start=1):
            if not isinstance(spec, dict):
                continue
            step = _create_step(case, {
                'seq': seq,
                'name': spec.get('name') or '',
                'host': spec.get('host') or case.host or '',
                'uri': spec.get('uri') or '',
                'method': (spec.get('method') or 'GET').upper(),
                'headers': spec.get('headers'),
                'query': spec.get('query'),
                'body': spec.get('body'),
                'extracts': spec.get('extracts') or [],
            })
            _replace_step_assertions(case, step, spec.get('assertions') or [])
            created.append(step)
        if created:
            first = created[0]
            case.host = first.host
            case.uri = first.uri
            case.method = first.method
            case.headers = first.headers
            case.query = first.query
            case.body = first.body
            case.save(update_fields=['host', 'uri', 'method', 'headers', 'query', 'body', 'updated_time'])
        return created

    @staticmethod
    def list_assertion_items(case):
        rows = list(case.assertion_rows.order_by('seq', 'id'))
        if rows:
            first_step_id = None
            steps = list(case.steps.order_by('seq', 'id')[:1])
            if steps:
                first_step_id = steps[0].id
                rows = [row for row in rows if row.step_id == first_step_id]
            if rows:
                return [row_to_item(row) for row in rows]
        return from_legacy(case.assertion, case.assertion_data)

    @staticmethod
    def list_runtime_steps(case):
        """执行器使用的步骤列表。每步是 dict，``model`` 指向 AutoApiStep，虚拟步骤为 None。"""
        rows = list(case.steps.order_by('seq', 'id'))
        if not rows:
            return [_synthetic_step(case)]
        return [_runtime_step(step) for step in rows]

    @staticmethod
    def save_assertion_results(case, details, step=None):
        """把本次断言结果按 seq 回写到断言行。skipped 的断言 last_passed 置空，表示没跑。"""
        if step is not None:
            rows = {row.seq: row for row in step.assertion_rows.all()}
        else:
            rows = {row.seq: row for row in case.assertion_rows.all()}
        _write_assertion_results(rows, details)


def _write_assertion_results(rows, details):
    for item in details or []:
        seq = item.get('seq')
        row = rows.get(seq)
        if row is None:
            continue
        if item.get('skipped'):
            row.last_passed = None
            row.last_actual = ''
            row.last_message = (item.get('message') or 'skipped')[:500]
        else:
            actual = item.get('actual')
            if isinstance(actual, (dict, list)):
                actual = dumps_json(actual)
            elif actual is None:
                actual = ''
            else:
                actual = str(actual)
            row.last_passed = bool(item.get('passed'))
            row.last_actual = actual
            row.last_message = (item.get('message') or '')[:500]
        row.save(update_fields=['last_passed', 'last_actual', 'last_message', 'updated_time'])


def _ensure_step_one(case):
    step = case.steps.filter(seq=1).first()
    if step is not None:
        step.host = case.host or step.host
        step.uri = case.uri or step.uri
        step.method = case.method or step.method
        step.headers = case.headers if case.headers != '' else step.headers
        step.query = case.query if case.query != '' else step.query
        step.body = case.body if case.body != '' else step.body
        step.save(update_fields=['host', 'uri', 'method', 'headers', 'query', 'body', 'updated_time'])
        return step
    return _create_step(case, {
        'seq': 1,
        'name': '',
        'host': case.host,
        'uri': case.uri,
        'method': case.method,
        'headers': case.headers,
        'query': case.query,
        'body': case.body,
        'extracts': [],
    })


def _create_step(case, spec):
    return AutoApiStep.objects.create(
        case=case,
        seq=spec['seq'],
        name=spec.get('name') or '',
        host=spec.get('host') or '',
        uri=spec.get('uri') or '',
        method=(spec.get('method') or 'GET').upper(),
        headers=_as_text(spec.get('headers')),
        query=_as_text(spec.get('query')),
        body=_as_text(spec.get('body')),
        extracts=dumps_json(normalize_extracts(spec.get('extracts'))),
    )


def _replace_step_assertions(case, step, items):
    AutoApiAssertion.objects.filter(step=step).delete()
    rows = []
    for seq, item in enumerate(items or [], start=1):
        if not isinstance(item, dict):
            continue
        row = AutoApiAssertion.objects.create(
            case=case,
            step=step,
            seq=seq,
            type=(item.get('type') or 'status'),
            spec=json.dumps(item_spec(item), ensure_ascii=False),
        )
        rows.append(row)
    return rows


def _runtime_step(step):
    assertions = [row_to_item(row) for row in step.assertion_rows.order_by('seq', 'id')]
    if not assertions:
        assertions = from_legacy()
    return {
        'model': step,
        'seq': step.seq,
        'name': step.name or '',
        'host': step.host,
        'uri': step.uri,
        'method': step.method or 'GET',
        'headers': parse_maybe_json(step.headers, {}),
        'query': parse_maybe_json(step.query, {}),
        'body': parse_maybe_json(step.body, None),
        'extracts': normalize_extracts(step.extracts),
        'assertions': assertions,
    }


def _synthetic_step(case):
    return {
        'model': None,
        'seq': 1,
        'name': '',
        'host': case.host,
        'uri': case.uri,
        'method': case.method or 'GET',
        'headers': parse_maybe_json(case.headers, {}),
        'query': parse_maybe_json(case.query, {}),
        'body': parse_maybe_json(case.body, None),
        'extracts': [],
        'assertions': CaseRepository.list_assertion_items(case),
    }


def serialize_assertion_row(row):
    item = row_to_item(row)
    item['last_passed'] = row.last_passed
    item['last_message'] = row.last_message
    if row.last_actual:
        try:
            item['last_actual'] = json.loads(row.last_actual)
        except (TypeError, ValueError):
            item['last_actual'] = row.last_actual
    else:
        item['last_actual'] = None
    return item


def serialize_case_assertions(case):
    steps = list(case.steps.order_by('seq', 'id'))
    if steps:
        rows = list(steps[0].assertion_rows.order_by('seq', 'id'))
        if rows:
            return [serialize_assertion_row(row) for row in rows]
    rows = list(case.assertion_rows.order_by('seq', 'id'))
    if rows:
        return [serialize_assertion_row(row) for row in rows]
    return normalize_assertions(case.assertions, case.assertion, case.assertion_data)


def serialize_step(step):
    assertions = [serialize_assertion_row(row) for row in step.assertion_rows.order_by('seq', 'id')]
    if not assertions:
        assertions = normalize_assertions(None, 200, None)
    return {
        'id': step.id,
        'seq': step.seq,
        'name': step.name or '',
        'host': step.host,
        'uri': step.uri,
        'method': step.method or 'GET',
        'headers': parse_maybe_json(step.headers, {}),
        'query': parse_maybe_json(step.query, {}),
        'body': parse_maybe_json(step.body, None),
        'extracts': normalize_extracts(step.extracts),
        'assertions': assertions,
    }


def serialize_case_steps(case):
    """列表和详情接口用的步骤结构。没有步骤行时返回由用例头合成的单步，id 为 None。"""
    rows = list(case.steps.order_by('seq', 'id'))
    if rows:
        return [serialize_step(step) for step in rows]
    return [{
        'id': None,
        'seq': 1,
        'name': '',
        'host': case.host,
        'uri': case.uri,
        'method': case.method or 'GET',
        'headers': parse_maybe_json(case.headers, {}),
        'query': parse_maybe_json(case.query, {}),
        'body': parse_maybe_json(case.body, None),
        'extracts': [],
        'assertions': serialize_case_assertions(case),
    }]
