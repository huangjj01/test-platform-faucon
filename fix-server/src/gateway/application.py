# 模拟器回调入口。独立根据收到的 FIX 消息响应，完全不读取客户端用例。

import traceback, os, json

from gateway.acceptor import Application, fields, send
from order.order_manager import Book

class Simulator(Application):
    def onLogon(self, session):

        self.book = Book()
        self.db = None
        if os.getenv('REDIS_HOST'):
            import redis
            self.db = redis.Redis(host=os.environ['REDIS_HOST'], decode_responses=True)
            self.key = 'book:' + str(session)
            state = json.loads(self.db.get(self.key) or '{}')
            self.book.active = state.get('active', {})
            self.book.seen = set(state.get('seen', []))
        print('logon' , session)

    def fromApp(self, message, session):
        try:
            request = fields(message)
            # 订单簿生成回报字典，使用收到请求时的 SessionID 发送。
            response = self.book.process(request)
            if self.db:
                self.db.set(self.key, json.dumps(dict(active=self.book.active, seen=list(self.book.seen))))
            print(request, '->', response)
            send(response, session)
        except Exception:
            traceback.print_exc()
