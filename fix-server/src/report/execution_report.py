# 构造 35=8 执行报告。撤改拒绝由订单簿直接返回 35=9。

from gateway.acceptor import now, uid


def execution_report(order, kind, key, ref, valid):
    # 无成交模拟中，改单事件 150=5 的订单仍处于 39=0，撤单后为 39=4。
    status = '4' if kind == 'F' else '0'
    # 每条回报分配新 17。14、6 始终为零，剩余量 151 在撤单后归零。
    report = {**order, '35': '8', '17': uid(), '11': key, '60': now(),
              '150': '5' if kind == 'G' else status, '39': status,
              '14': '0', '6': '0', '151': '0' if kind == 'F' else order['38']}
    if kind != 'D':
        report['41'] = ref
    # 到达此处的非法请求只可能是新单，事件与状态都改为拒绝。
    if not valid:
        report.update({'150': '8', '39': '8', '151': '0', '58': 'Invalid or duplicate order'})
    return {k: v for k, v in report.items() if v}
