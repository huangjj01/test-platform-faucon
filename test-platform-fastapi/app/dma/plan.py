# 编排入口。只处理 JSON 结构、顺序和动作约束，此阶段不会发送 FIX 消息。

import re
from decimal import Decimal

# 每个动作允许的额外字段。sequence 和 action 是公共字段。
ALLOWED = {'place': {'qty', 'price', 'symbol', 'side'}, 'replace': {'qty', 'price'},
           'cancel': set(), 'assert': {'expect'}}


MANAGED = {'8', '9', '10', '11', '34', '35', '41', '43', '49', '52', '56', '60', '122'}
ALIASES = {'symbol': '55', 'side': '54', 'qty': '38', 'price': '44'}


def business_tags(step):
    tags = step.get('tags', {})
    if not isinstance(tags, dict):
        raise ValueError('tags 必须是对象')
    for tag, value in tags.items():
        if (not re.fullmatch(r'[1-9][0-9]{0,8}', tag) or tag in MANAGED
                or type(value) not in (str, int) or not str(value).strip()
                or any(c in str(value) for c in ('\x01', '\r', '\n'))):
            raise ValueError(f'非法或由引擎管理的 Tag {tag}')
    result = {tag: str(value) for tag, value in tags.items()}
    for field, tag in ALIASES.items():
        if field in step:
            value = str(step[field])
            if tag in result and result[tag] != value:
                raise ValueError(f'字段 {field} 和 Tag {tag} 冲突')
            result[tag] = value
    return result


def validate(steps):
    # 记录下一步允许出现的动作，限制为单订单、一次请求对应一次断言。
    actions = {'place'}
    previous = None
    for step in steps:
        action = step.get('action')
        if action not in actions or step.keys() - {'action', 'sequence'} - ALLOWED[action] - ({'tags'} if action != 'assert' else set()):
            raise ValueError(f'expected {actions}, got {step}')
        if action == 'assert':
            expected = step.get('expect')
            if not isinstance(expected, dict) or not expected:
                raise ValueError('expect must be a nonempty tag map')
            for tag, value in expected.items():
                if not re.fullmatch('[1-9][0-9]*', tag) or type(value) not in (str, int, Decimal):
                    raise ValueError(f'invalid expectation {tag}={value}')
            # 撤单回报后用例必须结束。其余确认后允许结束、改单或撤单。
            actions = set() if previous == 'cancel' else {'cancel', 'replace'}
            continue
        tags = business_tags(step)
        if action == 'place' and (tags.get('54') not in ('1', '2') or not
                re.fullmatch(r'[A-Za-z0-9._-]+', tags.get('55', ''))):
            raise ValueError('place requires symbol and side 1/2')
        if action == 'replace' and not {'38', '44'}.intersection(tags):
            raise ValueError('replace requires qty or price')
        required = {'38', '44'} if action == 'place' and tags.get('40', '2') == '2' else (
            {'38'} if action == 'place' else set())
        for tag in required | ({'38', '44'} & tags.keys()):
            value = tags.get(tag, '')
            if not re.fullmatch(r'[0-9]+(?:\.[0-9]+)?', value) or Decimal(value) <= 0:
                raise ValueError(f'invalid Tag {tag}={value}')
        actions = {'assert'}
        previous = action
    if actions == {'assert'}:
        raise ValueError('missing final assert')


def normalize(cases):
    if not isinstance(cases, list) or not cases:
        raise ValueError('expected nonempty JSON array')
    for case in cases:
        name, steps = case['name'], case['data']
        if not isinstance(name, str) or not name.strip() or not isinstance(steps, list) or not steps:
            raise ValueError('invalid name or data')
        seq = [s['sequence'] for s in steps]
        if any(type(n) != int or n < 1 for n in seq) or len(set(seq)) != len(seq):
            raise ValueError(f'{name}: invalid or duplicate sequence')
        # 只重排当前用例的步骤，顶层数组顺序不变。sequence 和 FIX 的 34 独立。
        steps.sort(key=lambda s: s['sequence'])
        try:
            validate(steps)
        except ValueError as exc:
            raise ValueError(f'{name}: {exc}') from exc
    return cases
