# 订单动作适配。将 JSON 参数映射为 FIX 字段字典，交给 gateway 封装发送。

from gateway.initiator import now, uid


def build(step, order, variables):
    action = step['action']
    # 仅覆盖本次指定的字段，改单的 qty 表示新总量。
    for param, tag in [('symbol', '55'), ('side', '54'), ('qty', '38'), ('price', '44')]:
        if param in step:
            order[tag] = str(step[param])
    # 先保留旧 11 再生成新 11。例如撤单的 41 应指向改单请求号。
    variables['$previous'] = variables.get('$request')
    variables['$request'] = uid()
    # D 新单、G 改单、F 撤单。60 是客户端生成的 UTC 交易时间。
    msg = {**order, '35': {'place': 'D', 'replace': 'G', 'cancel': 'F'}[action],
           '11': variables['$request'], '60': now()}
    if action != 'place':
        msg['41'] = variables['$previous']
    if action == 'cancel':
        # 撤单请求不带价格和限价类型，保留订单快照里的价格供上下文使用。
        del msg['44']
    else:
        msg['40'] = '2'
    return msg
