# 模拟器常驻入口。主线程等待退出信号，QuickFIX 线程负责处理请求。

import signal
import threading

from gateway.acceptor import connect
from gateway.application import Simulator

if __name__ == '__main__':
    done = threading.Event()
    # 兼容终端中断与 Kubernetes 停止信号，退出 with 时统一关闭 Acceptor。
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: done.set())
    with connect(Simulator()):
        done.wait()
