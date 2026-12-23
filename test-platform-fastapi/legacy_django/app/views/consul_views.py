"""本机 Consul 的状态查看和手工注册。给本地调试用，注册时 force=True，
不受 INFRA_MODE=standalone 的跳过逻辑影响。
"""

import json
import logging

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from app.views.responses import fail_payload, success_payload
from utils.helper import deregister_service, register_service
from utils.local_deps import is_consul_available

logger = logging.getLogger(__name__)


def _platform_defaults():
    host = getattr(settings, 'HOST', '127.0.0.1')
    port = int(getattr(settings, 'PORT', 8000))
    return {
        'service_name': 'testing-platform',
        'service_id': f'testing-platform-local-{host}-{port}',
        'address': host,
        'port': port,
        'skip_health_check': True,
    }


def _list_agent_services():
    import consul

    client = consul.Consul(host=settings.CONSUL_HOST, port=int(settings.CONSUL_PORT))
    raw = client.agent.services() or {}
    services = []
    for service_id, item in raw.items():
        services.append({
            'id': item.get('ID') or service_id,
            'name': item.get('Service') or '',
            'address': item.get('Address') or '',
            'port': item.get('Port'),
            'tags': item.get('Tags') or [],
        })
    services.sort(key=lambda row: (row.get('name') or '', row.get('id') or ''))
    return services


@require_http_methods(['GET'])
def consul_status(request):
    available = is_consul_available()
    services = []
    error = ''
    if available:
        try:
            services = _list_agent_services()
        except Exception as exc:
            logger.warning('List consul services failed: %s', exc)
            error = str(exc)
    defaults = _platform_defaults()
    payload = success_payload()
    payload['data'] = {
        'infra_mode': getattr(settings, 'INFRA_MODE', 'standalone'),
        'use_consul': bool(getattr(settings, 'USE_CONSUL', False)),
        'enable_register': bool(getattr(settings, 'ENABLE_CONSUL_REGISTER', False)),
        'consul_host': getattr(settings, 'CONSUL_HOST', '127.0.0.1'),
        'consul_port': int(getattr(settings, 'CONSUL_PORT', 8500)),
        'available': available,
        'error': error,
        'defaults': defaults,
        'services': services,
    }
    return JsonResponse(payload)


@csrf_exempt
@require_http_methods(['POST'])
def consul_register(request):
    if not is_consul_available():
        return JsonResponse(
            {**fail_payload(), 'message': 'Consul 不可用，请先启动本机 Consul。'},
            status=400,
        )
    try:
        data = json.loads(request.body or '{}')
    except (json.JSONDecodeError, TypeError):
        return JsonResponse({**fail_payload(), 'message': 'Invalid request body.'}, status=400)

    defaults = _platform_defaults()
    service_name = (data.get('service_name') or defaults['service_name']).strip()
    address = (data.get('address') or defaults['address']).strip()
    try:
        port = int(data.get('port') if data.get('port') not in (None, '') else defaults['port'])
    except (TypeError, ValueError):
        return JsonResponse({**fail_payload(), 'message': 'port 必须是数字'}, status=400)
    service_id = (data.get('service_id') or f'{service_name}-{address}-{port}').strip()
    extra_tags = data.get('tags') or []
    if isinstance(extra_tags, str):
        extra_tags = [item.strip() for item in extra_tags.split(',') if item.strip()]
    skip_health_check = data.get('skip_health_check', True)
    if not service_name or not address:
        return JsonResponse({**fail_payload(), 'message': 'service_name 和 address 必填'}, status=400)

    try:
        register_service(
            service_name,
            service_id,
            address,
            port,
            skip_health_check=bool(skip_health_check),
            extra_tags=extra_tags,
            force=True,
        )
    except Exception as exc:
        logger.warning('Register consul service failed: %s', exc)
        return JsonResponse({**fail_payload(), 'message': str(exc)}, status=400)

    payload = success_payload()
    payload['data'] = {
        'service_name': service_name,
        'service_id': service_id,
        'address': address,
        'port': port,
    }
    return JsonResponse(payload)


@csrf_exempt
@require_http_methods(['POST'])
def consul_deregister(request):
    if not is_consul_available():
        return JsonResponse(
            {**fail_payload(), 'message': 'Consul 不可用，请先启动本机 Consul。'},
            status=400,
        )
    try:
        data = json.loads(request.body or '{}')
        service_id = (data.get('service_id') or '').strip()
    except (json.JSONDecodeError, TypeError, AttributeError):
        return JsonResponse({**fail_payload(), 'message': 'Invalid request body.'}, status=400)
    if not service_id:
        return JsonResponse({**fail_payload(), 'message': 'service_id 必填'}, status=400)
    try:
        deregister_service(service_id, force=True)
    except Exception as exc:
        logger.warning('Deregister consul service failed: %s', exc)
        return JsonResponse({**fail_payload(), 'message': str(exc)}, status=400)
    payload = success_payload()
    payload['data'] = {'service_id': service_id}
    return JsonResponse(payload)
