"""FixIn 专属字段、成交分类、时段和限额处理。"""
from collections import deque
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
from pathlib import Path
import re
import time
import xml.etree.ElementTree as ET

ZONE = timezone(timedelta(hours=8))


def trading_day():
    return datetime.now(ZONE).date().isoformat()


def check_config(env):
    version = env.get('FIX_VERSION', '')
    if version not in ('FIX.4.2', 'FIX.4.4'):
        raise ValueError('需指定 FIX_VERSION (FIX.4.2 / FIX.4.4)')
    for name in ('FIX_CLIENT_ID','FIX_SERVER_ID'):
        if not re.fullmatch(r'[A-Za-z0-9_.-]+', env.get(name, '')):
            raise ValueError('等待分配 ' + name)
    path = Path(env['FIX_DICTIONARY_DIR']) / ('OMS_FIX' + version[-3:].replace('.', '') + '.xml')
    if not path.is_file():
        raise ValueError('缺少 ' + str(path))
    root = ET.parse(path).getroot()
    if 'FIX.' + root.get('major','') + '.' + root.get('minor','') != version:
        raise ValueError('字典版本不符')
    fields = {f.get('number') for f in root.findall('./fields/field')}
    missing = {'9102','9107','9111','9300','6061','6062','6063','28201'} - fields
    if missing:
        raise ValueError('字典缺少 ' + str(sorted(missing)))
    return path


def normalize(tags, dictionary=None):
    t = dict(tags)
    if t['35'] == 'F':
        required = {'11', '41', '1', '60'}
    elif t['35'] == 'D':
        t.setdefault('21', '1')
        required = set()
        for name, choices in {'21':['1'],'54':['1','2'],'40':['1','2'],'167':['CS'],
                              '59':['0'],'9107':['1','2'],'9111':['A','B'],
                              '6061':['5','8','9','10']}.items():
            if name in t and t[name] not in choices:
                raise ValueError('非法 Tag ' + name)
        if t.get('9111') == 'A' and (t.get('54') != '1' or t.get('40') != '2'):
            raise ValueError('金额模式要求限价买入')
        if t.get('40') == '2':
            required.add('44')
        for tag in ('38','44'):
            if tag in t and (not re.fullmatch(r'[0-9]+(?:\.[0-9]+)?', t[tag]) or Decimal(t[tag]) <= 0):
                raise ValueError('非法量价 ' + tag)
        if t.get('6061') in ('8','9','10'):
            start, end = [datetime.strptime(t[k],'%Y%m%d-%H:%M:%S') for k in ('6062','6063')]
            if end <= start:
                raise ValueError('算法结束时间必须晚于开始时间')
        if t.get('6061') == '10' or '28201' in t:
            if not re.fullmatch('[0-9]{1,3}',t.get('28201','')) or not 1 <= int(t['28201']) <= 100:
                raise ValueError('参与率必须为 1–100')
    else:
        raise ValueError('FixIn 仅支持 D 和 F，未发送')
    if dictionary is not None:
        root = ET.parse(dictionary).getroot()
        definition = root.find(f"./messages/message[@msgtype='{t['35']}']")
        if definition is None:
            raise ValueError(f"字典没有定义消息 {t['35']}")
        definitions = {field.get('name'): field for field in root.findall('./fields/field')}
        allowed = {'35'}
        for field in definition.findall('field'):
            spec = definitions[field.get('name')]
            tag = spec.get('number')
            if tag in t:
                value = t[tag]
                choices = {entry.get('enum') for entry in spec.findall('value')}
                kind = spec.get('type')
                if (choices and value not in choices
                        or kind == 'CHAR' and len(value) != 1
                        or kind == 'BOOLEAN' and value not in ('Y', 'N')
                        or kind in ('INT', 'NUMINGROUP', 'SEQNUM', 'LENGTH') and not re.fullmatch(r'-?[0-9]+', value)
                        or kind in ('QTY', 'PRICE', 'AMT', 'FLOAT', 'PRICEOFFSET', 'PERCENTAGE')
                        and not re.fullmatch(r'-?[0-9]+(?:\.[0-9]+)?', value)):
                    raise ValueError(f'Tag {tag} 不符合字典类型或枚举')
            allowed.add(tag)
            if field.get('required') == 'Y':
                required.add(tag)
        if set(t) - allowed:
            raise ValueError('未支持字段 ' + str(sorted(set(t) - allowed)))
    elif t['35'] == 'D':
        required.update('11 21 55 54 38 40 1 15 207 9102 9107 9111'.split())
    for tag in sorted(required):
        if not t.get(tag, '').strip():
            raise ValueError('缺少 Tag ' + tag)
    return t


class Quota:
    def __init__(self):
        self.config = None
        self.sent = deque()

    def update(self, value):
        self.config = None
        try:
            q = json.loads(value)
            if not isinstance(q,dict) or type(q.get('enabled')) is not bool:
                return
            if q['enabled']:
                limits = [q['windowSeconds'],q['maxMessagesPerWindow'],q.get('perTypeQuota',{}).get('D',1)]
                if any(type(v) is not int or v <= 0 for v in limits):
                    return
            self.config = q
        except (KeyError,TypeError,ValueError,AttributeError):
            pass

    def take(self, kind):
        if kind == 'F':
            return
        q = self.config
        if q is None:
            raise ValueError('9300 未知，禁止新单')
        if not q['enabled']:
            return
        now = time.monotonic()
        while self.sent and self.sent[0] <= now-q['windowSeconds']:
            self.sent.popleft()
        limit = q['maxMessagesPerWindow']
        if len(self.sent) >= min(limit,q.get('perTypeQuota',{}).get('D',limit)):
            raise ValueError('RATE_LIMIT_EXCEEDED')
        self.sent.append(now)
