# 编排与通信的交接点。execute 每次只处理一个 JSON 步骤。

from actions.assertion import check
from actions.orders import build
from gateway.initiator import send
from report.events import log


def execute(gw, state, step, timeout, event):
    if step['action'] == 'assert':
        # 按当前 ClOrdID 等待回报。该消息也可能在进入 assert 前就被回调放入队列。
        actual = gw.receive(state.variables['$request'], timeout)
        log(**event, received=actual)
        # 先校验，再提交订单快照。断言抛错时本次变更不会写入 order。
        check(actual, step['expect'], state.variables)
        return state.confirm(actual)
    if not gw.ready.is_set():
        raise ConnectionError('logged out')
    # 以最近确认的量价为基础构造下一次请求，避免直接修改已确认订单。
    state.pending = state.order.copy()
    msg = build(step, state.pending, state.variables)
    # 这里只提交发送。是否收到业务确认由下一步 assert 决定。
    send(msg, gw.session)
    log(**event, sent=msg)
    return True
