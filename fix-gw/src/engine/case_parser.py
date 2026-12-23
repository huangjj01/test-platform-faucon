# 编排入口。只处理 JSON 结构、顺序和动作约束，此阶段不会发送 FIX 消息。

import json
import re
from decimal import Decimal

# 每个动作允许的额外字段。sequence 和 action 是公共字段。
ALLOWED = {'place': {'qty', 'price', 'symbol', 'side'}, 'replace': {'qty', 'price'},
           'cancel': set(), 'assert': {'expect'}}


def validate(steps):
    # 记录下一步允许出现的动作，限制为单订单、一次请求对应一次断言。
    actions = {'place'}
    previous = None
    for step in steps:
        action = step.get('action')
        if action not in actions or step.keys() - {'action', 'sequence'} - ALLOWED[action]:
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
        if action == 'place':
            if str(step.get('side')) not in ('1', '2') or not re.fullmatch(
                    r'[A-Za-z0-9._-]+', step.get('symbol', '')):
                raise ValueError('place requires symbol and side 1/2')
        if action == 'replace' and not {'qty', 'price'}.intersection(step):
            raise ValueError('replace requires qty or price')
        # place 要求量价齐全。replace 只校验提供的字段，其余值在发单时继承。
        for field in ('qty', 'price'):
            if field in step or action == 'place':
                value = str(step.get(field))
                pattern = r'[0-9]+' if field == 'qty' else r'[0-9]+(?:\.[0-9]+)?'
                if not re.fullmatch(pattern, value) or Decimal(value) <= 0:
                    raise ValueError(f'invalid {field}={value}')
        actions = {'assert'}
        previous = action
    if actions == {'assert'}:
        raise ValueError('missing final assert')


def load(path):
    with open(path, encoding='utf-8') as stream:
        # 保留 JSON 小数的十进制精度，避免从二进制浮点数还原价格。
        cases = json.load(stream, parse_float=Decimal)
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
