# 单例编排。控制步骤循环及失败范围，将每一步的业务操作委托给 execute。

from engine.context import Context
from engine.step_runner import execute
from report.events import log


def run_case(gw, case, timeout):
    # 每条用例重新创建上下文，阻止前一条用例的订单号和量价被继承。
    state = Context()
    for index, step in enumerate(case['data']):
        event = dict(case=case['name'], sequence=step['sequence'], action=step['action'])
        try:
            accepted = execute(gw, state, step, timeout, event)
            # 即使按预期收到了拒绝，也不能继续沿用被拒请求号发下一单。
            if not accepted and index + 1 < len(case['data']):
                raise AssertionError('cannot continue after rejection')
            if step['action'] == 'assert':
                log(**event, result='PASS')
        # 字段不符或等待超时仅结束当前用例。连接异常继续抛到 main。
        except (AssertionError, TimeoutError) as exc:
            log(**event, result='FAIL', error=str(exc), request=state.variables.get('$request'))
            return False
    return True
