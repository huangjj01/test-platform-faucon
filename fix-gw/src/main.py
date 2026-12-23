# 套件入口。一个进程持有一个 Gateway，所有用例串行复用已登录的会话。

import argparse
from pathlib import Path

from engine import case_parser
from engine.case_runner import run_case
from gateway.application import Gateway
from gateway.initiator import connect
from report.events import log

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('file', nargs='?', default=Path(__file__).resolve().parents[1] / 'cases/case-demo.json')
    parser.add_argument('--timeout', type=int, default=5)
    parser.add_argument('--login-timeout', type=int, default=15)
    args = parser.parse_args()
    gw = Gateway()
    try:
        # 进入 with 只启动通信线程。收到 onLogon 后 ready 才会置位，退出 with 时统一停机。
        with connect(gw):
            if not gw.ready.wait(args.login_timeout):
                raise ConnectionError('logon timeout')
            log(session=str(gw.session), status='connected')
            # 先校验整批用例，避免运行到一半才发现后面有非法步骤。
            plan = case_parser.load(args.file)
            # run_case 返回布尔值。sum 会逐个执行所有用例，False 计为 0，不会短路。
            passed = sum(run_case(gw, case, args.timeout) for case in plan)
            log(total=len(plan), passed=passed, failed=len(plan)-passed)
            return int(passed != len(plan))
    # 配置、登录或未被用例层处理的异常终止整批，退出码 2 与断言失败的 1 区分。
    except Exception as exc:
        log(error=str(exc), result='ERROR')
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
