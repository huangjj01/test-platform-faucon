"""把需求收成用例草稿。

平台覆盖 group / host，按团队已有名称改名，再用 ``validate_case_payload`` 检查。
校验失败只再请求模型一次。本模块不落库、不发被测请求。
"""

import json

from app.auto_api.validate import validate_case_payload
from app.config import settings

_METHODS = {'GET', 'POST', 'PUT', 'PATCH', 'DELETE'}
_MAX_CASES = 1
_MAX_STEPS = 5
_NAME_LIMIT = 100
_STEP_NAME_LIMIT = 100
_URI_LIMIT = 256
_EXAMPLE_LIMIT = 4000
_ASSERTION_KEYS = ('type', 'expect', 'path', 'sql', 'params')

SYSTEM_PROMPT = """你是接口自动化用例生成器。只输出一个 JSON 对象，不要 Markdown。
输入是一条已经评审通过的测试用例。只把它翻成一条自动化用例，不要新增场景，不要改步骤含义。
顶层键只有 cases，数组只能有 1 条。
这条用例只含 name、stop_on_fail、steps。不要输出 group 和 host。name 用评审用例标题。
每个 step 含 name、uri、method、headers、query、body、extracts、assertions。最多 5 步。
method 只能是 GET、POST、PUT、PATCH、DELETE。
headers 和 query 是对象。extracts 是数组，元素形如 {"as":"token","path":"data.token"}。
${变量} 只能出现在声明了该 extracts 的步骤之后。
assertions 的 type 只能是 status、json、db。评审步骤里的期望写成这些断言。
status.expect 是整数。json 必须有 path 和 expect，不确定具体值时 expect 用 "*"。
db 只能是单条带 WHERE 的 SELECT，参数用 %(name)s。评审用例没写要查库时不要生成 db 断言。
spec 为空时，uri 用评审用例里出现的路径；没有路径就用 /TODO，断言只留 status 200。禁止编造看似真实的字段。
"""


class DraftRateLimited(Exception):
    pass


class DraftUnavailable(Exception):
    pass


class DraftModelError(Exception):
    def __init__(self, detail):
        self.detail = str(detail)[:80]
        super().__init__(self.detail)


class DraftResult(object):
    def __init__(self, valid, repaired, cases, errors):
        self.valid = valid
        self.repaired = repaired
        self.cases = cases
        self.errors = errors


def consume_draft_quota(user_id):
    """先占一次额度。Redis 不可用时拒绝生成，避免无限调用模型。"""
    from app.native_redis import redis_connection as client
    if client is None:
        raise DraftUnavailable()
    try:
        import redis
    except ImportError:
        raise DraftUnavailable()
    limit = _hourly_limit()
    key = 'case-draft:{0}'.format(user_id)
    try:
        count = int(client.incr(key))
        if count == 1:
            client.expire(key, 3600)
    except redis.RedisError:
        raise DraftUnavailable()
    if count > limit:
        raise DraftRateLimited()


def load_example_steps(user, team, group):
    """同团队、同分组最近更新的一条用例，只留步骤结构。没有则返回 None。"""
    from sqlalchemy import select

    from app.auto_api.json_util import parse_maybe_json
    from app.models.native import AutoApiInfo, AutoApiStep
    from app.native_db import SessionLocal

    team_id = getattr(team, 'id', team)
    user_role = user.get('role') if isinstance(user, dict) else None
    with SessionLocal() as db:
        query = select(AutoApiInfo).where(AutoApiInfo.team_id == team_id, AutoApiInfo.group == group)
        if user_role != 'admin' and isinstance(user, dict) and user.get('team_id'):
            query = query.where(AutoApiInfo.team_id == user.get('team_id'))
        case = db.scalar(query.order_by(AutoApiInfo.updated_time.desc()).limit(1))
        if case is None:
            return None
        rows = db.scalars(select(AutoApiStep).where(AutoApiStep.case_id == case.id).order_by(AutoApiStep.seq)).all()
        serialized = []
        for row in rows:
            serialized.append({
                'name': row.name,
                'uri': row.uri,
                'method': row.method,
                'headers': parse_maybe_json(row.headers, {}),
                'query': parse_maybe_json(row.query, {}),
                'body': row.body,
                'extracts': parse_maybe_json(row.extracts, []),
                'assertions': [],
            })
    steps = []
    for step in serialized:
        assertions = []
        for item in step.get('assertions') or []:
            if not isinstance(item, dict):
                continue
            assertions.append({
                key: item.get(key) for key in _ASSERTION_KEYS if key in item
            })
        steps.append({
            'name': step.get('name') or '',
            'uri': step.get('uri') or '',
            'method': step.get('method') or 'GET',
            'headers': step.get('headers') or {},
            'query': step.get('query') or {},
            'body': step.get('body'),
            'extracts': step.get('extracts') or [],
            'assertions': assertions,
        })
    return steps


def generate_drafts(requirement, group, host, spec, taken_names, example_steps, complete, preferred_name=''):
    """``complete(messages)`` 返回 JSON 对象，或抛出调用方自己的限流/模型异常。

    ``requirement`` 是已评审用例的文本，不是原始需求。``preferred_name`` 覆盖模型起的名字。
    """
    raw = complete(_initial_messages(requirement, group, host, spec, example_steps))
    prepared, errors = _prepare(raw, group, host, set(taken_names), preferred_name)
    repaired = False
    if errors:
        repaired = True
        raw = complete(_repair_messages(prepared, errors))
        prepared, errors = _prepare(raw, group, host, set(taken_names), preferred_name)
    if errors:
        return DraftResult(False, repaired, [], errors)
    return DraftResult(True, repaired, prepared, [])


def _hourly_limit():
    try:
        limit = int(getattr(settings, 'LLM_DRAFT_HOURLY_LIMIT', 20))
    except (TypeError, ValueError):
        return 20
    if limit < 1:
        return 20
    return limit


def _initial_messages(requirement, group, host, spec, example_steps):
    example = example_steps
    if example_steps is not None:
        encoded = json.dumps(example_steps, ensure_ascii=False)
        if len(encoded) > _EXAMPLE_LIMIT:
            example = encoded[:_EXAMPLE_LIMIT]
    content = json.dumps({
        'requirement': requirement,
        'host': host,
        'group': group,
        'spec': spec or '',
        'example_steps': example,
    }, ensure_ascii=False)
    return [
        {'role': 'system', 'content': SYSTEM_PROMPT},
        {'role': 'user', 'content': content},
    ]


def _repair_messages(cases, errors):
    content = json.dumps({
        'instruction': '只改错误字段，场景不要增删',
        'cases': [_for_model(case) for case in cases],
        'errors': errors,
    }, ensure_ascii=False)
    return [
        {'role': 'system', 'content': SYSTEM_PROMPT},
        {'role': 'user', 'content': content},
    ]


def _for_model(case):
    return {
        'name': case.get('name') or '',
        'stop_on_fail': bool(case.get('stop_on_fail')),
        'steps': case.get('steps') or [],
    }


def _prepare(payload, group, host, taken, preferred_name=''):
    cases = _require_cases(payload)
    prepared = []
    errors = []
    for index, raw in enumerate(cases[:_MAX_CASES]):
        if preferred_name and index == 0 and isinstance(raw, dict):
            raw = dict(raw)
            raw['name'] = preferred_name[:_NAME_LIMIT]
        if not isinstance(raw, dict):
            errors.append({'case': index, 'path': 'steps', 'message': '用例必须是对象'})
            continue
        case = _rewrite_case(raw, index + 1, group, host, taken)
        prepared.append(case)
        for err in validate_case_payload(case):
            errors.append({
                'case': index,
                'path': err.get('path') or '',
                'message': err.get('message') or '',
            })
    return prepared, errors


def _require_cases(payload):
    if not isinstance(payload, dict):
        raise DraftModelError('invalid_response')
    cases = payload.get('cases')
    if not isinstance(cases, list) or not cases:
        raise DraftModelError('invalid_response')
    return cases


def _rewrite_case(raw, index, group, host, taken):
    steps = []
    raw_steps = raw.get('steps')
    if isinstance(raw_steps, list):
        for spec in raw_steps[:_MAX_STEPS]:
            if isinstance(spec, dict):
                steps.append(_rewrite_step(spec, host))
    name, renamed_from = _unique_name(raw.get('name'), index, taken)
    return {
        'name': name,
        'group': group,
        'host': host,
        'stop_on_fail': _as_bool(raw.get('stop_on_fail')),
        'renamed_from': renamed_from,
        'steps': steps,
    }


def _rewrite_step(spec, host):
    method = str(spec.get('method') or 'GET').upper()
    if method not in _METHODS:
        method = 'GET'
    headers = spec.get('headers')
    query = spec.get('query')
    extracts = spec.get('extracts')
    assertions = spec.get('assertions')
    return {
        'name': str(spec.get('name') or '')[:_STEP_NAME_LIMIT],
        'host': host,
        'uri': str(spec.get('uri') or '')[:_URI_LIMIT],
        'method': method,
        'headers': headers if isinstance(headers, dict) else {},
        'query': query if isinstance(query, dict) else {},
        'body': spec.get('body'),
        'extracts': extracts if isinstance(extracts, list) else [],
        'assertions': assertions if isinstance(assertions, list) else [],
    }


def _unique_name(raw, index, taken):
    base = str(raw or '').strip()
    if not base:
        base = 'draft-{0}'.format(index)
    base = base[:_NAME_LIMIT]
    if base not in taken:
        taken.add(base)
        return base, ''
    renamed_from = base
    number = 2
    while number < 10000:
        suffix = '-{0}'.format(number)
        candidate = base[:_NAME_LIMIT - len(suffix)] + suffix
        if candidate not in taken:
            taken.add(candidate)
            return candidate, renamed_from
        number += 1
    fallback = 'draft-{0}'.format(index)
    taken.add(fallback)
    return fallback, renamed_from


def _as_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ('1', 'true', 'yes')
    if isinstance(value, (int, float)):
        return value != 0
    return False
