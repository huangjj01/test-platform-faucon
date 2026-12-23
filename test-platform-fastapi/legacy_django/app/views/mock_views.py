"""Mock：管理接口在 /api/mock/ 下，命中逻辑是 serve_mock。

serve_mock 同时挂在 /pfa/ 和根路由的兜底规则上，所以请求 path 必须和库存的 path 完全一致
（含 /pfa 前缀）。查找结果用 lru_cache 缓存，增删时 cache_clear。
delay 在返回前同步 sleep，单位毫秒，会占用一个 worker 线程。

管理接口的响应体沿用 code=0/1 + msg，和平台其它接口的 code=200 不同。
"""

import json
import logging
import time
from functools import lru_cache

from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from rest_framework.views import APIView

from app.models import MockApiInfo
from app.serializers import MockApiInfoSerializer
from app.views.pagination import StandardPagination
from app.views.responses import fail_payload, mock_fail_payload, mock_success_payload, success_payload

logger = logging.getLogger(__name__)


class MockApiListView(APIView):
    def get(self, request, *args, **kwargs):
        path = request.GET.get('path')
        response_data = mock_success_payload()
        result = {}
        if path:
            queryset = MockApiInfo.objects.filter(path=path)
            ser = MockApiInfoSerializer(instance=queryset, many=True)
            result['totalAccount'] = len(ser.data)
            result['list'] = ser.data
            response_data['data'] = result
            return JsonResponse(response_data)

        queryset = MockApiInfo.objects.all().order_by('-create_time')
        count = queryset.count()
        page = StandardPagination().paginate_queryset(queryset=queryset, request=request, view=self)
        ser = MockApiInfoSerializer(instance=page, many=True)
        result['list'] = ser.data
        result['totalAccount'] = count
        response_data['data'] = result
        return JsonResponse(response_data)


@csrf_exempt
@require_http_methods(['POST'])
def add_mock_api(request):
    try:
        data = json.loads(request.body)
        path = data['path']
        response = data['response']
    except (json.JSONDecodeError, KeyError, TypeError):
        return JsonResponse({**mock_fail_payload(), 'msg': 'Invalid request body.'}, status=400)

    status = int(data.get('status') or 200)
    delay = data.get('delay')
    delay = int(delay) if delay not in (None, '') else None
    if isinstance(response, (dict, list)):
        response = json.dumps(response)

    MockApiInfo.objects.update_or_create(
        path=path,
        defaults={
            'response': response,
            'status': status,
            'delay': delay,
            'create_time': timezone.now(),
        },
    )
    get_data.cache_clear()
    return JsonResponse(mock_success_payload())


@csrf_exempt
@require_http_methods(['POST'])
def del_mock_api(request):
    try:
        data = json.loads(request.body)
        path = data['path']
    except (json.JSONDecodeError, KeyError, TypeError):
        return JsonResponse({**mock_fail_payload(), 'msg': 'Invalid request body.'}, status=400)
    MockApiInfo.objects.filter(path=path).delete()
    get_data.cache_clear()
    return JsonResponse(mock_success_payload())


@csrf_exempt
def serve_mock(request):
    """按 path 返回预设响应。几个保留路径直接返回平台自己的 success，避免被当成未配置的 Mock。"""
    path = request.path
    if path in ('/prometheus', '/metrics', '/health', '/favicon.ico', '/undefined'):
        return JsonResponse(success_payload())

    cached = get_data(path)
    if cached is None:
        _log_mock_request(request, found=False)
        return JsonResponse(
            {**fail_payload(), 'message': 'Mock path not configured.'},
            status=404,
        )
    data, status, delay = cached
    _log_mock_request(request, found=True, status=status, delay=delay)
    if delay:
        time.sleep(delay / 1000)
    try:
        payload = json.loads(data)
    except (TypeError, ValueError):
        return JsonResponse({'raw': data}, safe=False, status=status)
    return JsonResponse(payload, safe=False, status=status)


def _decode_body(request, limit=4096):
    raw = request.body or b''
    if not raw:
        return ''
    text = raw.decode(getattr(request, 'encoding', None) or 'utf-8', errors='replace')
    if len(text) > limit:
        return text[:limit] + f'...({len(text)} chars)'
    return text


def _log_mock_request(request, found, status=None, delay=None):
    headers = {key: '[redacted]' for key in request.headers}
    query = request.GET.dict()
    logger.info(
        'mock %s %s found=%s status=%s delay_ms=%s client=%s query=%s headers=%s body=%s',
        request.method,
        request.path,
        found,
        status,
        delay,
        request.META.get('REMOTE_ADDR'),
        query,
        headers,
        _decode_body(request),
    )


@lru_cache(maxsize=10240)
def get_data(path):
    mock_api_info = MockApiInfo.objects.filter(path=path).values('response', 'status', 'delay').first()
    if not mock_api_info:
        return None
    return mock_api_info['response'], mock_api_info['status'], mock_api_info['delay']
