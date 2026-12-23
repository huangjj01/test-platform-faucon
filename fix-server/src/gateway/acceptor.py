# QuickFIX 会话封装。监听测试端口，在请求所属会话上回复。

from pathlib import Path
import os
import tempfile
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

import quickfix as fix


# 生成业务标识。FIX 消息序号 34 由引擎单独维护。
def uid():
    return uuid.uuid4().hex[:20]


# FIX 交易时间使用 UTC，截取至毫秒精度。
def now():
    return datetime.now(timezone.utc).strftime('%Y%m%d-%H:%M:%S.%f')[:-3]


# SOH 分隔字段，每项只按首个等号切分。当前平铺字典无法保留重复组。
def fields(message):
    return dict(pair.split('=', 1) for pair in message.toString().split('\x01') if pair)


def send(data, session):
    msg = fix.Message()
    # 35 放在消息头，调用方提供的其余字段放在消息体。会话头由引擎补齐。
    msg.getHeader().setField(fix.MsgType(data['35']))
    for tag, value in data.items():
        if tag != '35':
            msg.setField(fix.StringField(int(tag), str(value)))
    # 发送返回值只反映本地提交情况，对端处理结果需另看回报。
    if not fix.Session.sendToTarget(msg, session):
        raise ConnectionError('sendToTarget failed')


class Application(fix.Application):
    # 回调给出引擎创建的 SessionID，此时尚未完成登录。
    def onCreate(self, session):
        self.session = session

    # 以下空回调使用引擎默认行为，子类按需覆盖，例如处理登出。
    def toAdmin(self, message, session):
        pass

    def fromAdmin(self, message, session):
        pass

    def toApp(self, message, session):
        pass

    def onLogout(self, session):
        pass


@contextmanager
def connect(app):
    client = os.getenv('FIX_CLIENT_ID', 'FIX-GW')
    target = os.getenv('FIX_SERVER_ID', 'FIX-SERVER')
    host = os.getenv('FIX_HOST', '127.0.0.1')
    port = int(os.getenv('FIX_PORT', '5001'))
    config = Path(__file__).resolve().parents[2] / 'config/acceptor.cfg'
    # 将模板中的连接参数写入临时配置，SessionSettings 读取后即可关闭文件。
    with tempfile.NamedTemporaryFile(mode='w') as file:
        template = config.read_text()
        if os.getenv("FIX_STORE"):
            template = template.replace("ResetOnLogon=Y", "ResetOnLogon=N").replace("ResetOnLogout=Y", "ResetOnLogout=N")
            template = template.replace("[DEFAULT]", "[DEFAULT]\nPersistMessages=Y\nFileStorePath=" + os.environ["FIX_STORE"])
        file.write(template.format(client=client, target=target, host=host, port=port))
        file.flush()
        settings = fix.SessionSettings(file.name)

    store = fix.FileStoreFactory(settings) if os.getenv("FIX_STORE") else fix.MemoryStoreFactory()
    engine = fix.ThreadedSocketAcceptor(app, store, settings)
    engine.start()
    try:
        # 调用方在 with 代码块内使用会话，即使发生异常也执行 finally。
        yield
    finally:
        engine.stop()
