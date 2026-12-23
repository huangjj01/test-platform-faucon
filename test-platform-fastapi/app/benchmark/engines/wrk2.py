"""HTTP 压测用的 wrk2：把用例字段收成容器环境变量，再把 wrk2 的文本输出解析成指标。

``build_job_env`` 会拒绝不合法的 URL、线程数、QPS 和方法，避免这些值被拼进容器命令。
``build_command`` 只用于写进结果，方便对照；真正执行的命令在 bench/http/entrypoint.sh 里，
两边的参数约定要保持一致。

解析是尽力而为：正则对不上的字段留 None 或 0，由调用方用「有没有解析出关键指标」判断成败。
"""

import json
import re

_DURATION_RE = re.compile(r'^(\d+)([smh])?$')
_REQUESTS_RE = re.compile(
    r'([\d,]+)\s+requests in\s+([\d.]+)s,\s+([0-9.]+\s*[KMGTP]?B)\s+read',
    re.I,
)
_RPS_RE = re.compile(r'Requests/sec:\s+([\d.]+)')
_LATENCY_RE = re.compile(
    r'Latency\s+([0-9.]+)(us|ms|s)\s+([0-9.]+)(us|ms|s)\s+([0-9.]+)(us|ms|s)',
    re.I,
)
_PERCENTILE_RE = re.compile(r'^\s*(50|99)\.000%\s+([0-9.]+)(us|ms|s)', re.I | re.M)
_SOCKET_RE = re.compile(
    r'Socket errors:\s+connect\s+(\d+),\s+read\s+(\d+),\s+write\s+(\d+),\s+timeout\s+(\d+)',
    re.I,
)
_NON2XX_RE = re.compile(r'Non-2xx or 3xx responses:\s+(\d+)', re.I)
_URL_RE = re.compile(r'^https?://[^\s;|&$`()]+$')
_INT_RE = re.compile(r'^\d+$')
_QPS_RE = re.compile(r'^\d+(\.\d+)?$')


def duration_seconds(duration):
    raw = str(duration or '10s').strip()
    match = _DURATION_RE.match(raw)
    if not match:
        return 10
    value = int(match.group(1))
    unit = match.group(2) or 's'
    if unit == 'm':
        return value * 60
    if unit == 'h':
        return value * 3600
    return value


def normalize_duration(duration):
    raw = str(duration or '10s').strip()
    if _DURATION_RE.match(raw):
        if raw[-1:].isalpha():
            return raw
        return raw + 's'
    return '10s'


def _to_ms(value, unit):
    number = float(value)
    unit = unit.lower()
    if unit == 'us':
        return round(number / 1000.0, 3)
    if unit == 's':
        return round(number * 1000.0, 3)
    return round(number, 3)


def _parse_headers(raw):
    if raw in (None, ''):
        return ''
    if isinstance(raw, dict):
        items = raw
    else:
        text = str(raw).strip()
        if not text:
            return ''
        try:
            parsed = json.loads(text)
        except (TypeError, ValueError):
            parsed = None
        if isinstance(parsed, dict):
            items = parsed
        else:
            return text.replace('\\n', '\n')
    lines = []
    for key, value in items.items():
        name = str(key).strip()
        if not name:
            continue
        lines.append('%s: %s' % (name, value))
    return '\n'.join(lines)


def build_job_env(testing_detail):
    """把用例收成容器环境变量。不合法直接抛 ValueError，由视图转成 400。"""
    url = (testing_detail.get('urls') or '').strip()
    if not _URL_RE.match(url):
        raise ValueError('urls must be a single http(s) URL.')
    threads = str(testing_detail.get('threads') or '2').strip() or '2'
    connections = str(testing_detail.get('connections') or '10').strip() or '10'
    if not _INT_RE.match(threads) or not _INT_RE.match(connections):
        raise ValueError('threads and connections must be integers.')
    duration = normalize_duration(testing_detail.get('duration') or '10s')
    qps = str(testing_detail.get('qps') or '').strip()
    if qps and not _QPS_RE.match(qps):
        raise ValueError('qps must be a number.')
    method = str(testing_detail.get('http_type') or 'GET').strip().upper() or 'GET'
    if method not in ('GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD'):
        raise ValueError('http_type is not allowed.')
    return {
        'TARGET_URL': url,
        'THREADS': threads,
        'CONNECTIONS': connections,
        'DURATION': duration,
        'QPS': qps,
        'HTTP_METHOD': method,
        'HEADERS': _parse_headers(testing_detail.get('headers')),
        'BODY': testing_detail.get('msg') or '',
    }


def build_command(env):
    parts = [
        'wrk2',
        '-t' + env['THREADS'],
        '-c' + env['CONNECTIONS'],
        '-d' + env['DURATION'],
    ]
    if env.get('QPS'):
        parts.append('-R' + env['QPS'])
    parts.append('--latency')
    parts.append(env['TARGET_URL'])
    return ' '.join(parts)


def parse_wrk2_output(raw):
    """解析 wrk2 标准输出。返回 ``(metrics, 是否解析出关键指标)``。延迟统一换算成毫秒。"""
    text = raw or ''
    metrics = {
        'requests': None,
        'duration_sec': None,
        'rps': None,
        'transfer': None,
        'latency': {},
        'errors': {
            'connect': 0,
            'read': 0,
            'write': 0,
            'timeout': 0,
            'non2xx': 0,
        },
    }
    requests_match = _REQUESTS_RE.search(text)
    if requests_match:
        metrics['requests'] = int(requests_match.group(1).replace(',', ''))
        metrics['duration_sec'] = float(requests_match.group(2))
        metrics['transfer'] = requests_match.group(3).replace(' ', '')
    rps_match = _RPS_RE.search(text)
    if rps_match:
        metrics['rps'] = float(rps_match.group(1))
    latency_match = _LATENCY_RE.search(text)
    if latency_match:
        metrics['latency']['avg_ms'] = _to_ms(latency_match.group(1), latency_match.group(2))
        metrics['latency']['stdev_ms'] = _to_ms(latency_match.group(3), latency_match.group(4))
        metrics['latency']['max_ms'] = _to_ms(latency_match.group(5), latency_match.group(6))
    for percentile, value, unit in _PERCENTILE_RE.findall(text):
        metrics['latency']['p%s_ms' % percentile] = _to_ms(value, unit)
    socket_match = _SOCKET_RE.search(text)
    if socket_match:
        metrics['errors']['connect'] = int(socket_match.group(1))
        metrics['errors']['read'] = int(socket_match.group(2))
        metrics['errors']['write'] = int(socket_match.group(3))
        metrics['errors']['timeout'] = int(socket_match.group(4))
    non2xx_match = _NON2XX_RE.search(text)
    if non2xx_match:
        metrics['errors']['non2xx'] = int(non2xx_match.group(1))
    parsed = bool(
        metrics['requests'] is not None
        or metrics['rps'] is not None
        or metrics['latency']
    )
    return metrics, parsed
