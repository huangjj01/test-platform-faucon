"""读 /work/case.json，跑解释器，写 /work/result.json。

退出码：0 通过，1 断言失败，2 环境失败，3 case.json 无法读取。
"""

import json
import sys

from interpreter import path_has_login, run
from session import PlaywrightSession


def main():
    try:
        with open('/work/case.json', encoding='utf-8') as handle:
            case = json.load(handle)
    except (OSError, ValueError) as exc:
        _write(_env_result('invalid case.json: %s' % exc))
        return 3
    if not isinstance(case, dict):
        _write(_env_result('invalid case.json'))
        return 3

    storage = case.get('storage_state_path') or ''
    if storage:
        try:
            with open(storage, encoding='utf-8') as handle:
                parsed = json.load(handle)
        except (OSError, ValueError):
            _write(_env_result('storage state 不是合法 JSON'))
            return 2
        if not isinstance(parsed, dict):
            _write(_env_result('storage state 不是对象'))
            return 2

    session = PlaywrightSession(case)
    try:
        session.start()
    except Exception as exc:
        _write(_env_result(str(exc)))
        session.close()
        return 2

    try:
        if storage and case.get('login_path'):
            session.goto(case.get('base_url') or '')
            if path_has_login(session.current_url(), case.get('login_path')):
                shot = ''
                try:
                    shot = session.screenshot(0)
                except Exception:
                    shot = ''
                result = _env_result('登录态失效')
                result['steps'] = [{
                    'seq': 0,
                    'name': '登录态',
                    'action': 'goto',
                    'status': 'failed',
                    'duration_ms': 0,
                    'expected': '',
                    'actual': session.current_url(),
                    'error': '登录态失效',
                    'flaky': False,
                    'screenshot': shot,
                    'extracts': {},
                }]
                _write(result)
                _stop_trace(session, True)
                return 2
        result = run(case, session)
        _stop_trace(session, result.get('conclusion') != 'passed')
        _write(result)
        conclusion = result.get('conclusion')
        if conclusion == 'passed':
            return 0
        if conclusion == 'failed':
            return 1
        return 2
    except Exception as exc:
        _write(_env_result(str(exc)))
        _stop_trace(session, True)
        return 2
    finally:
        session.close()


def _stop_trace(session, save):
    try:
        session.stop_trace(save)
    except Exception:
        pass


def _env_result(message):
    return {
        'version': 1,
        'conclusion': 'env_failed',
        'duration_ms': 0,
        'error': message,
        'steps': [],
    }


def _write(result):
    with open('/work/result.json', 'w', encoding='utf-8') as handle:
        json.dump(result, handle, ensure_ascii=False)


if __name__ == '__main__':
    sys.exit(main())
