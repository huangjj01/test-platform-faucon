# 模拟订单簿。active 按最新有效 ClOrdID 索引，seen 记录当前登录期间出现过的请求号。

import re

from gateway.acceptor import uid
from report.execution_report import execution_report

# 整股数量只接受正整数，价格允许小数。去掉零和小数点后必须有非零数字。
def positive(value, integer=False):
    pattern = r'[0-9]+' if integer else r'[0-9]+(?:\.[0-9]+)?'
    return bool(re.fullmatch(pattern, value) and value.strip('0.'))


class Book:
    def __init__(self):
        self.active = {}
        self.seen = set()

    def process(self, msg):
        # 35 决定动作，41 查找原订单，11 标识本次请求。
        kind, ref, key = msg['35'], msg.get('41', ''), msg.get('11', '')
        old = self.active.get(ref)
        if kind not in ('D', 'G', 'F'):
            return {'35': 'j', '372': kind, '380': '3', '58': 'Unsupported request'}
        # 请求号先查重再登记，即使请求被拒也记入 seen。
        duplicate = key in self.seen
        self.seen.add(key)
        valid = (key and not duplicate and msg.get('55') and msg.get('54') in ('1', '2')
                 and positive(msg.get('38', ''), True))
        if kind != 'F':
            valid = valid and msg.get('40') == '2' and positive(msg.get('44', ''))
        if kind != 'D':
            # 撤改失败直接回复 35=9，保留原订单。434=1 表示撤单，2 表示改单。
            if not valid or not old or any(old[t] != msg[t] for t in ('55', '54')):
                return {'35': '9', '11': key, '41': ref, '37': old['37'] if old else 'NONE',
                        '39': '0' if old else '8', '434': '1' if kind == 'F' else '2',
                        '58': 'Unknown order or invalid request'}
            # 验证通过后旧 11 失效。改单稍后以新 11 写回，撤单则移出活动表。
            del self.active[ref]
        order = {t: msg.get(t, '') for t in ('55', '54', '38', '44', '40')}
        # 同一笔委托在整个撤改链上沿用服务端订单号。
        order['37'] = uid() if kind == 'D' else old['37']
        if kind == 'F':
            order = old
        elif valid:
            self.active[key] = order
        return execution_report(order, kind, key, ref, valid)
