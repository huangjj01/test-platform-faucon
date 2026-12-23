"""压测用例的增删改查和执行。

HTTP 和 Kafka/Locust 的执行模型不同，接口却是同一套：
- 保存用例时 bench_type 来自 query 参数 selectedOption，不在 body 里。
- /benchmark/expansion 对 http 直接返回 local-docker，因为执行时才起容器。
- /benchmark/execTesting 对 http 的响应多一个 data.run_id，结果用 /benchmark/getResult 轮询。
- 上传文件走 multipart，落到 MEDIA_ROOT；带 name 时挂到用例上，否则记成业务配置。

正在执行（Redis 锁或 status=running）的用例不允许修改和删除。
"""

import json
import logging
import os

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from rest_framework.views import APIView

from app.benchmark import docker_scale
from app.benchmark.manager import BenchmarkManager
from app.common.consul_client import get_bench_types
from app.common.redis_client import RedisClient
from app.models import BenchmarkBusiness, BenchmarkBusinessCfg, BenchmarkTesting
from app.serializers import BenchmarkBusinessCfgSerializer, BenchmarkTestingSerializer
from app.views.pagination import StandardPagination
from app.views.responses import fail_payload, success_payload

logger = logging.getLogger(__name__)
redis_client = RedisClient()
benchmark_manager = BenchmarkManager()


@csrf_exempt
@require_http_methods(['POST'])
def add_benchmark_test(request):
    """POST /benchmark/addBenchmarkTesing。同名且类型一致则覆盖；类型不一致则拒绝。"""
    bench_type = request.GET.get('selectedOption')
    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, TypeError):
        return JsonResponse({**fail_payload(), 'message': 'Invalid request body.'}, status=400)

    name = data.get('name')
    if not name or bench_type not in ('http', 'kafka', 'locust'):
        return JsonResponse({**fail_payload(), 'message': 'name and bench_type are required.'}, status=400)
    if benchmark_manager.is_running(name):
        response_data = fail_payload()
        response_data['message'] = '执行中，不能修改'
        return JsonResponse(response_data)

    defaults = _case_defaults(bench_type, data)
    existing = BenchmarkTesting.objects.filter(name=name).first()
    if existing and existing.bench_type != bench_type:
        response_data = fail_payload()
        response_data['message'] = '该用例名称已存在且跟当前压测分类不符，请更换名称'
        return JsonResponse(response_data)
    BenchmarkTesting.objects.update_or_create(name=name, defaults=defaults)
    return JsonResponse(success_payload())


class BenchmarkCaseListView(APIView):
    def get(self, request, *args, **kwargs):
        bench_type = request.GET.get('selectedOption')
        name = request.GET.get('name')
        biz_name = request.GET.get('biz_name')
        response_data = success_payload()
        if name:
            queryset = BenchmarkTesting.objects.filter(name=name)
            ser = BenchmarkTestingSerializer(instance=queryset, many=True)
            response_data['totalAccount'] = queryset.count()
            response_data['data'] = ser.data
            return JsonResponse(response_data)

        queryset = BenchmarkTesting.objects.all().order_by('-create_time')
        if bench_type:
            queryset = queryset.filter(bench_type=bench_type)
        if biz_name:
            queryset = queryset.filter(biz_name=biz_name)
        count = queryset.count()
        pager_roles = StandardPagination().paginate_queryset(queryset=queryset, request=request, view=self)
        ser = BenchmarkTestingSerializer(instance=pager_roles, many=True)
        response_data['totalAccount'] = count
        response_data['data'] = ser.data
        return JsonResponse(response_data)


class BenchmarkConfigListView(APIView):
    def get(self, request, *args, **kwargs):
        biz_name = request.GET.get('c')
        queryset = BenchmarkBusinessCfg.objects.all().order_by('-create_time')
        if biz_name:
            queryset = queryset.filter(biz_name=biz_name)
        count = queryset.count()
        pager_roles = StandardPagination().paginate_queryset(queryset=queryset, request=request, view=self)
        ser = BenchmarkBusinessCfgSerializer(instance=pager_roles, many=True)
        response_data = success_payload()
        response_data['totalAccount'] = count
        response_data['data'] = ser.data
        return JsonResponse(response_data)


@require_http_methods(['GET'])
def delete_benchmark(request):
    name = request.GET.get('name')
    if not name:
        return JsonResponse({**fail_payload(), 'message': 'name is required.'}, status=400)
    if benchmark_manager.is_running(name):
        response_data = fail_payload()
        response_data['message'] = '执行中，不能删除'
        return JsonResponse(response_data)
    file_path = benchmark_manager.get_file(name)
    _delete_local_file(file_path)
    BenchmarkTesting.objects.filter(name=name).delete()
    return JsonResponse(success_payload())


@require_http_methods(['GET'])
def del_benchmark_business_cfg(request):
    file_path = request.GET.get('file')
    _delete_local_file(file_path)
    BenchmarkBusinessCfg.objects.filter(file=file_path).delete()
    return JsonResponse(success_payload())


@require_http_methods(['GET'])
def terminate_testing(request):
    name = request.GET.get('name')
    if not name:
        return JsonResponse({**fail_payload(), 'message': 'name is required.'}, status=400)
    testing_detail = benchmark_manager.get_testing(name)
    if testing_detail and testing_detail.get('bench_type') == 'http':
        benchmark_manager.send_stop(name)
    else:
        benchmark_manager.finish_testing(name)
    benchmark_manager.update_testing_state(name, master='del')
    return JsonResponse(success_payload())


@require_http_methods(['GET'])
def expansion(request):
    """GET /benchmark/expansion。为 kafka/locust 拉起 replicas 个 Agent 容器。"""
    bench_type = request.GET.get('bench_type')
    replicas = request.GET.get('replicas')
    if bench_type not in ('http', 'kafka', 'locust') or not replicas:
        return JsonResponse({**fail_payload(), 'message': 'bench_type and replicas are required.'}, status=400)
    if bench_type == 'http':
        response_data = success_payload()
        response_data['message'] = 'HTTP jobs start a container on execute; expansion is not required.'
        response_data['run_id'] = ''
        response_data['instances'] = ['local-docker']
        return JsonResponse(response_data)
    try:
        run_id, workers = docker_scale.scale(bench_type, int(replicas))
    except Exception as exc:
        logger.exception('Docker expansion failed')
        response_data = fail_payload()
        response_data['message'] = str(exc)
        return JsonResponse(response_data, status=400)
    response_data = success_payload()
    response_data['run_id'] = run_id
    response_data['instances'] = [worker.host for worker in workers]
    return JsonResponse(response_data)


@require_http_methods(['GET'])
def execute_benchmark(request):
    """GET /benchmark/execTesting。locust 全局只允许一组在跑。"""
    name = request.GET.get('name')
    if not name:
        return JsonResponse({**fail_payload(), 'message': 'name is required.'}, status=400)
    testing_detail = benchmark_manager.get_testing(name)
    if not testing_detail:
        return JsonResponse({**fail_payload(), 'message': 'case not found.'}, status=404)
    if testing_detail['bench_type'] == 'locust' and redis_client.exists('locust_test'):
        response_data = fail_payload()
        response_data['message'] = 'locust正在被使用，请先停止正在执行的用例'
        return JsonResponse(response_data)
    try:
        result = benchmark_manager.exec_testing(name)
    except (ValueError, RuntimeError) as exc:
        response_data = fail_payload()
        response_data['message'] = str(exc)
        return JsonResponse(response_data, status=400)
    if result is False:
        response_data = fail_payload()
        response_data['message'] = '请检查instance是否过期或者是否重复执行'
        return JsonResponse(response_data)
    response_data = success_payload()
    if testing_detail['bench_type'] == 'http':
        response_data['data'] = {'run_id': result}
    return JsonResponse(response_data)


@require_http_methods(['GET'])
def get_benchmark_host_list(request):
    response = success_payload()
    response['list'] = ['local-docker']
    return JsonResponse(response)


@require_http_methods(['GET'])
def get_benchmark_host_go(request):
    response = success_payload()
    response['list'] = benchmark_manager.get_host_go()
    return JsonResponse(response)


@require_http_methods(['GET'])
def get_benchmark_host_locust(request):
    response = success_payload()
    response['list'] = benchmark_manager.get_host_locust()
    return JsonResponse(response)


@require_http_methods(['GET'])
def get_benchmark_result(request):
    name = request.GET.get('name')
    testing = BenchmarkTesting.objects.filter(name=name).values('result').first()
    response = success_payload()
    raw = testing['result'] if testing else None
    if raw:
        try:
            response['result'] = json.loads(raw)
        except (TypeError, ValueError):
            response['result'] = raw
    else:
        response['result'] = None
    return JsonResponse(response)


@require_http_methods(['GET'])
def send_stop(request):
    name = request.GET.get('name')
    if not name:
        return JsonResponse({**fail_payload(), 'message': 'name is required.'}, status=400)
    benchmark_manager.send_stop(name)
    return JsonResponse(success_payload())


@csrf_exempt
@require_http_methods(['POST'])
def upload_file(request):
    upload = request.FILES.get('file')
    if not upload:
        return JsonResponse(fail_payload(), status=400)
    biz_name = request.POST.get('biz_name') or 'default'
    name = request.POST.get('name')
    extra_path = request.POST.get('path') or ''
    relative = os.path.join(biz_name, extra_path.strip('/'), upload.name).replace('\\', '/')
    dest = os.path.join(settings.MEDIA_ROOT, relative)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(dest, 'wb') as handle:
        for chunk in upload.chunks():
            handle.write(chunk)
    if name:
        benchmark_manager.update_testing_state(name, file=relative)
    else:
        BenchmarkBusinessCfg.objects.update_or_create(
            file=relative,
            defaults={'biz_name': biz_name, 'path': os.path.join(biz_name, extra_path).replace('\\', '/')},
        )
    return JsonResponse(success_payload())


@require_http_methods(['GET'])
def get_bench_type(request):
    response = success_payload()
    response['list'] = get_bench_types()
    return JsonResponse(response)


@require_http_methods(['GET'])
def add_biz(request):
    biz_name = request.GET.get('biz_name')
    if not biz_name:
        return JsonResponse({**fail_payload(), 'message': 'biz_name is required.'}, status=400)
    BenchmarkBusiness.objects.update_or_create(biz_name=biz_name)
    response = success_payload()
    return JsonResponse(response)


@require_http_methods(['GET'])
def get_biz_list(request):
    response = success_payload()
    response['list'] = list(BenchmarkBusiness.objects.values('biz_name'))
    return JsonResponse(response)


def _case_defaults(bench_type, data):
    defaults = {
        'bench_type': bench_type,
        'biz_name': data.get('biz_name', ''),
        'instance': data.get('instance', ''),
        'msg': data.get('msg', ''),
        'headers': data.get('headers', ''),
    }
    if bench_type == 'http':
        defaults.update({
            'threads': data.get('threads', ''),
            'duration': data.get('duration', ''),
            'connections': data.get('connections', ''),
            'qps': data.get('qps', data.get('retard', '')),
            'urls': data.get('urls', ''),
            'key': data.get('path', ''),
            'http_type': data.get('http_type', ''),
        })
    elif bench_type == 'kafka':
        defaults.update({
            'topic': data.get('topic', ''),
            'count': data.get('count') or '0',
            'delay': data.get('delay') or '0',
            'key': data.get('key', ''),
            'thread_ops': data.get('thread_ops', ''),
        })
    return defaults


def _delete_local_file(relative):
    if not relative:
        return
    full = os.path.join(settings.MEDIA_ROOT, relative)
    if os.path.isfile(full):
        os.remove(full)
