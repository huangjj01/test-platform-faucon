"""Prometheus text metrics for the Django process.

`/metrics` is the scrape endpoint. `/prometheus` stays the old health JSON
alias so existing probes do not start failing.

指标存在进程内存里：多进程部署（如 gunicorn 多 worker）时每个 worker 各算各的，
需要 prometheus_client 的 multiprocess 模式才能聚合。当前用 runserver 单进程，没有这个问题。
"""

import time

from django.http import HttpResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

REQUESTS = Counter(
    'testplatform_http_requests_total',
    'HTTP requests handled by the Python test platform',
    ['method', 'handler', 'status'],
)
LATENCY = Histogram(
    'testplatform_http_request_duration_seconds',
    'HTTP request latency in the Python test platform',
    ['method', 'handler'],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)


def _handler(request):
    """取路由模板作为 handler 标签，而不是原始 path。

    原始 path 里可能带 run_id 等变量，也可能是任意 Mock 路径，
    直接作为标签会导致时间序列数量爆炸（高基数）。
    """
    match = getattr(request, 'resolver_match', None)
    if match is None:
        return 'unmatched'
    return match.route or match.view_name or 'unknown'


class MetricsMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        started = time.perf_counter()
        response = self.get_response(request)
        # 抓取请求本身不计入，避免指标被 Prometheus 的抓取频率污染。
        if request.path == '/metrics':
            return response
        handler = _handler(request)
        REQUESTS.labels(request.method, handler, str(response.status_code)).inc()
        LATENCY.labels(request.method, handler).observe(time.perf_counter() - started)
        return response


def metrics_view(_request):
    return HttpResponse(generate_latest(), content_type=CONTENT_TYPE_LATEST)
