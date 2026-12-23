# 客户端异步回调。QuickFIX 线程负责入队，执行步骤的线程负责取消息。

import queue
import threading
import time

from gateway.initiator import Application, fields
from report.events import log

class Gateway(Application):
    def __init__(self):
        super().__init__()
        # ready 表示 FIX 登录完成。inbox 是当前会话共享的线程安全队列。
        self.ready = threading.Event()
        self.inbox = queue.Queue()

    def onLogon(self, session):
        self.ready.set()

    def onLogout(self, session):
        self.ready.clear()
        # 用哨兵唤醒正在等待回报的线程，使断线立即上报。
        self.inbox.put(None)

    def fromAdmin(self, message, session):
        data = fields(message)
        # 将会话拒绝和登出传给等待者。心跳等管理消息由引擎处理。
        if data['35'] in ('3', '5'):
            self.inbox.put(data)

    # 回调内只复制字段，避免阻塞通信线程或跨线程保留原生消息对象。
    def fromApp(self, message, session):
        self.inbox.put(fields(message))

    def receive(self, key, timeout):
        # 整次等待共用一个单调时钟截止点，无关回报不会延长超时。
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f'no response to {key}')
            try:
                data = self.inbox.get(timeout=remaining)
            except queue.Empty:
                raise TimeoutError(f'no response to {key}') from None
            if data is None or data['35'] in ('3', '5', 'j'):
                raise ConnectionError(f'session or business error: {data}')
            # 当前仅允许一个待确认请求。按 11 取首条匹配回报，其他消息记录后丢弃。
            if data.get('11') == key:
                return data
            log(ignored=data)
