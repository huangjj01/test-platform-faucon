"""从需求生成可评审用例。

内置 skill 只影响这一段写哪些场景。结果落在 ReviewCase，status 初始为 draft。
校验失败只再请求模型一次。不生成 HTTP 请求，也不写自动化用例。
"""

import json

from app.auto_api.case_draft import DraftModelError

SKILLS = (
    {
        'id': 'main',
        'name': '主流程',
        'instruction': '只按需求里写明的成功路径拆场景。一条场景一条用例。不要补充需求没写的失败。',
    },
    {
        'id': 'boundary',
        'name': '边界值',
        'instruction': '针对需求里出现的输入补边界：空、缺失、最小、最大、刚好越界。每条边界一条用例。',
    },
    {
        'id': 'exception',
        'name': '异常',
        'instruction': '补需求里写明或输入本身会导致的失败：业务拒绝、状态不对、重复提交。不要编造错误码。',
    },
    {
        'id': 'permission',
        'name': '权限',
        'instruction': '补未登录、无权限、越权访问。需求没涉及账号时只出未登录一条。',
    },
)

_SKILL_BY_ID = {item['id']: item for item in SKILLS}
_PRIORITIES = {'P0', 'P1', 'P2'}
_MAX_CASES = 8
_MAX_PER_SKILL = 3
_MAX_STEPS = 8
_TITLE_LIMIT = 200
_TEXT_LIMIT = 500
_PRECONDITION_LIMIT = 2000

SYSTEM_PROMPT = """你是测试用例编写助手。只输出一个 JSON 对象，不要 Markdown。
顶层键只有 cases。每条用例含 title、precondition、priority、skill、steps。
priority 只能是 P0、P1、P2。skill 必须是本次请求 skills 里的 id。
steps 是数组，元素只含 action 和 expected。这是给人评审的操作和期望。
不要写 HTTP 方法、URL、请求体、状态码或 JSON 断言。
每个 skill 最多 3 条，总共最多 8 条。需求没写到的系统不要编。
"""


class ReviewResult(object):
    def __init__(self, valid, repaired, cases, errors):
        self.valid = valid
        self.repaired = repaired
        self.cases = cases
        self.errors = errors


def list_skills():
    return [{'id': item['id'], 'name': item['name']} for item in SKILLS]


def selected_skills(skill_ids):
    """按请求顺序去重。未知 id 抛 ValueError。"""
    if not isinstance(skill_ids, list) or not skill_ids:
        raise ValueError('skills')
    chosen = []
    seen = set()
    for skill_id in skill_ids:
        if not isinstance(skill_id, str) or skill_id not in _SKILL_BY_ID or skill_id in seen:
            if not isinstance(skill_id, str) or skill_id not in _SKILL_BY_ID:
                raise ValueError('skills')
            continue
        seen.add(skill_id)
        chosen.append(_SKILL_BY_ID[skill_id])
    if not chosen:
        raise ValueError('skills')
    return chosen


def generate_review_cases(requirement, skills, complete):
    """``skills`` 是 selected_skills 的返回值。不落库。"""
    allowed = {item['id'] for item in skills}
    raw = complete(_initial_messages(requirement, skills))
    prepared, errors = _prepare(raw, allowed)
    repaired = False
    if errors:
        repaired = True
        raw = complete(_repair_messages(prepared, errors))
        prepared, errors = _prepare(raw, allowed)
    if errors:
        return ReviewResult(False, repaired, [], errors)
    return ReviewResult(True, repaired, prepared, [])


def format_review_case(case):
    """第二段提示词用的文本。不含原始需求，避免模型绕过评审另写场景。"""
    lines = [
        '标题: {0}'.format(case.title),
        '前置条件: {0}'.format(case.precondition or '无'),
        '优先级: {0}'.format(case.priority),
        '技能: {0}'.format(case.skill),
        '步骤:',
    ]
    for index, step in enumerate(load_steps(case.steps), start=1):
        lines.append('{0}. 操作: {1}'.format(index, step.get('action') or ''))
        lines.append('   期望: {0}'.format(step.get('expected') or ''))
    return '\n'.join(lines)


def load_steps(raw):
    if isinstance(raw, list):
        data = raw
    else:
        try:
            data = json.loads(raw or '[]')
        except (TypeError, ValueError):
            return []
    if not isinstance(data, list):
        return []
    steps = []
    for item in data:
        if isinstance(item, dict):
            steps.append({
                'action': item.get('action') or '',
                'expected': item.get('expected') or '',
            })
    return steps


def dump_steps(steps):
    return json.dumps(steps, ensure_ascii=False)


def visible_review_cases(user):
    from sqlalchemy import select

    from app.models.native import ReviewCase
    from app.native_db import SessionLocal

    with SessionLocal() as db:
        query = select(ReviewCase)
        role = user.get('role') if isinstance(user, dict) else None
        if role != 'admin':
            query = query.where(ReviewCase.team_id == (user.get('team_id') if isinstance(user, dict) else None))
        return list(db.scalars(query.order_by(ReviewCase.id.desc())).all())


def serialize_review_case(case):
    return {
        'id': case.id,
        'team_id': case.team_id,
        'title': case.title,
        'precondition': case.precondition,
        'priority': case.priority,
        'skill': case.skill,
        'steps': load_steps(case.steps),
        'requirement': case.requirement,
        'status': case.status,
        'created_by': case.created_by,
        'create_time': case.create_time.isoformat(),
        'updated_time': case.updated_time.isoformat(),
    }


def _initial_messages(requirement, skills):
    content = json.dumps({
        'requirement': requirement,
        'skills': [
            {'id': item['id'], 'instruction': item['instruction']}
            for item in skills
        ],
    }, ensure_ascii=False)
    return [
        {'role': 'system', 'content': SYSTEM_PROMPT},
        {'role': 'user', 'content': content},
    ]


def _repair_messages(cases, errors):
    content = json.dumps({
        'instruction': '只改错误字段，场景不要增删',
        'cases': cases,
        'errors': errors,
    }, ensure_ascii=False)
    return [
        {'role': 'system', 'content': SYSTEM_PROMPT},
        {'role': 'user', 'content': content},
    ]


def _prepare(payload, allowed):
    cases = _require_cases(payload)
    prepared = []
    errors = []
    counts = {}
    for index, raw in enumerate(cases):
        if len(prepared) >= _MAX_CASES:
            break
        if not isinstance(raw, dict):
            errors.append({'case': index, 'path': 'title', 'message': '用例必须是对象'})
            continue
        skill = str(raw.get('skill') or '').strip()
        if skill in allowed and counts.get(skill, 0) >= _MAX_PER_SKILL:
            continue
        if skill in allowed:
            counts[skill] = counts.get(skill, 0) + 1
        case, case_errors = _normalize_case(raw, allowed)
        prepared.append(case)
        for err in case_errors:
            errors.append({'case': index, 'path': err['path'], 'message': err['message']})
    if not prepared and not errors:
        raise DraftModelError('invalid_response')
    return prepared, errors


def _require_cases(payload):
    if not isinstance(payload, dict):
        raise DraftModelError('invalid_response')
    cases = payload.get('cases')
    if not isinstance(cases, list) or not cases:
        raise DraftModelError('invalid_response')
    return cases


def _normalize_case(raw, allowed):
    errors = []
    title = str(raw.get('title') or '').strip()
    if not title:
        errors.append({'path': 'title', 'message': '标题不能为空'})
    title = title[:_TITLE_LIMIT]
    precondition = str(raw.get('precondition') or '').strip()[:_PRECONDITION_LIMIT]
    priority = str(raw.get('priority') or 'P1').strip().upper()
    if priority not in _PRIORITIES:
        priority = 'P1'
    skill = str(raw.get('skill') or '').strip()
    if skill not in allowed:
        errors.append({'path': 'skill', 'message': 'skill 不在本次选择里'})
    steps, step_errors = _normalize_steps(raw.get('steps'))
    errors.extend(step_errors)
    return {
        'title': title,
        'precondition': precondition,
        'priority': priority,
        'skill': skill,
        'steps': steps,
    }, errors


def _normalize_steps(raw):
    if not isinstance(raw, list) or not raw:
        return [], [{'path': 'steps', 'message': '至少需要一个步骤'}]
    steps = []
    errors = []
    for index, item in enumerate(raw[:_MAX_STEPS]):
        prefix = 'steps[{0}]'.format(index)
        if not isinstance(item, dict):
            errors.append({'path': prefix, 'message': '步骤必须是对象'})
            continue
        action = str(item.get('action') or '').strip()
        expected = str(item.get('expected') or '').strip()
        if not action:
            errors.append({'path': prefix + '.action', 'message': '操作不能为空'})
        if not expected:
            errors.append({'path': prefix + '.expected', 'message': '期望不能为空'})
        steps.append({
            'action': action[:_TEXT_LIMIT],
            'expected': expected[:_TEXT_LIMIT],
        })
    if not steps and not errors:
        errors.append({'path': 'steps', 'message': '至少需要一个步骤'})
    return steps, errors


def parse_edited_case(data):
    """人工修改。非法字段抛 ValueError，由视图返回 400。"""
    if not isinstance(data, dict):
        raise ValueError('invalid')
    title = data.get('title')
    precondition = data.get('precondition', '')
    priority = data.get('priority', 'P1')
    steps = data.get('steps')
    if not isinstance(title, str) or not isinstance(precondition, str) or not isinstance(priority, str):
        raise ValueError('invalid')
    title = title.strip()
    precondition = precondition.strip()
    priority = priority.strip().upper()
    if not title or len(title) > _TITLE_LIMIT or len(precondition) > _PRECONDITION_LIMIT:
        raise ValueError('invalid')
    if priority not in _PRIORITIES:
        raise ValueError('invalid')
    normalized, errors = _normalize_steps(steps)
    if errors or not normalized:
        raise ValueError('invalid')
    return {
        'title': title,
        'precondition': precondition,
        'priority': priority,
        'steps': normalized,
    }
