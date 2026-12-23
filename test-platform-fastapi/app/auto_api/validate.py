"""保存前的静态检查，不访问数据库、不发请求。Agent 的 validateCase 和人工保存前都可以用。

规则：
- 至少一步，且每步 uri 非空。
- ``${var}`` 只能引用前面步骤 extracts 里声明过的名字（同一步里先用后提取也不行）。
- db 断言的 SQL 过 ``_illegal_assert_sql``；它的 params 同样做变量检查。
  以 ``$response`` 开头的名字被排除——那是断言模块的响应引用，不是模板变量。

返回的 errors 是 ``{path, message}`` 列表，path 用 ``steps[0].assertions[1].sql`` 这种下标，方便前端定位。
"""

import re

from app.auto_api.assertions_native import _illegal_assert_sql, normalize_assertions, normalize_extracts

_VAR = re.compile(r'\$\{(\w+)\}')


def validate_case_payload(data):
    """检查一份用例请求体。没有 steps 数组时按单接口字段（host/uri/assertions）合成一步再查。"""
    errors = []
    steps = _normalize_steps(data)
    if not steps:
        errors.append({'path': 'steps', 'message': '至少需要一个接口步骤'})
        return errors

    available = set()
    for index, step in enumerate(steps, start=1):
        prefix = f'steps[{index - 1}]'
        if not step.get('uri'):
            errors.append({'path': f'{prefix}.uri', 'message': 'uri 不能为空'})
        for field in ('host', 'uri', 'headers', 'query', 'body'):
            for var_name in _collect_vars(step.get(field)):
                if var_name not in available:
                    errors.append({
                        'path': f'{prefix}.{field}',
                        'message': f'未定义变量 ${{{var_name}}}',
                    })
        for assertion_index, item in enumerate(step.get('assertions') or [], start=1):
            ap = f'{prefix}.assertions[{assertion_index - 1}]'
            kind = (item.get('type') or '').lower()
            if kind == 'db':
                illegal = _illegal_assert_sql((item.get('sql') or '').strip())
                if illegal:
                    errors.append({'path': f'{ap}.sql', 'message': illegal})
                for var_name in _collect_vars(item.get('params')):
                    if var_name not in available and not str(var_name).startswith('$response'):
                        errors.append({
                            'path': f'{ap}.params',
                            'message': f'未定义变量 ${{{var_name}}}',
                        })
        for extract in step.get('extracts') or []:
            name = extract.get('as') or extract.get('name')
            if not name:
                errors.append({'path': f'{prefix}.extracts', 'message': 'extract 缺少 as'})
            elif not extract.get('path'):
                errors.append({'path': f'{prefix}.extracts', 'message': f'extract {name} 缺少 path'})
        for extract in step.get('extracts') or []:
            name = extract.get('as') or extract.get('name')
            if name:
                available.add(name)
    return errors


def _normalize_steps(data):
    raw_steps = data.get('steps')
    if isinstance(raw_steps, list) and raw_steps:
        steps = []
        for spec in raw_steps:
            if not isinstance(spec, dict):
                continue
            steps.append({
                'host': spec.get('host') or data.get('host') or '',
                'uri': spec.get('uri') or '',
                'method': (spec.get('method') or data.get('method') or 'GET').upper(),
                'headers': spec.get('headers') if spec.get('headers') is not None else {},
                'query': spec.get('query') if spec.get('query') is not None else {},
                'body': spec.get('body'),
                'extracts': normalize_extracts(spec.get('extracts')),
                'assertions': normalize_assertions(
                    spec.get('assertions'),
                    spec.get('assertion') or 200,
                    spec.get('assertion_data') or spec.get('assertionData'),
                ),
            })
        return steps
    return [{
        'host': data.get('host') or '',
        'uri': data.get('uri') or '',
        'method': (data.get('method') or 'GET').upper(),
        'headers': data.get('headers') if data.get('headers') is not None else {},
        'query': data.get('query') if data.get('query') is not None else {},
        'body': data.get('body'),
        'extracts': [],
        'assertions': normalize_assertions(
            data.get('assertions'),
            data.get('assertion') or 200,
            data.get('assertion_data') or data.get('assertionData'),
        ),
    }]


def _collect_vars(value):
    names = set()
    if isinstance(value, str):
        names.update(_VAR.findall(value))
    elif isinstance(value, dict):
        for item in value.values():
            names.update(_collect_vars(item))
    elif isinstance(value, list):
        for item in value:
            names.update(_collect_vars(item))
    return names
