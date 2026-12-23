"""登录、登出、当前用户信息。

登录成功后 Django 会发 session cookie，同时把 session_key 放进响应的 data.token。
前端两种用法都可以：浏览器靠 cookie（需要 withCredentials），
非浏览器客户端可以把这个值当 sessionid cookie 带回。它不是 Bearer token。
"""

import json

from django.contrib.auth import authenticate, login, logout
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from app.auth_utils import build_user_info
from app.views.responses import fail_payload, success_payload


@csrf_exempt
def login_view(request):
    if request.method != 'POST':
        return JsonResponse(
            {**fail_payload(), 'message': 'Method not allowed.'},
            status=405,
        )

    try:
        parsed_data = json.loads(request.body)
        username = parsed_data['username']
        password = parsed_data['password']
    except (json.JSONDecodeError, KeyError, TypeError):
        return JsonResponse(
            {**fail_payload(), 'message': 'Invalid request body.'},
            status=400,
        )

    user = authenticate(request, username=username, password=password)
    if user is None:
        return JsonResponse(
            {**fail_payload(), 'message': 'Account and password are incorrect.'},
            status=401,
        )

    login(request, user)
    response_data = success_payload()
    response_data['data'] = {
        'token': request.session.session_key,
        'name': user.get_username(),
        'info': build_user_info(user),
    }
    return JsonResponse(response_data)


@csrf_exempt
def logout_view(request):
    logout(request)
    return JsonResponse(success_payload())


@require_http_methods(['GET'])
def get_user_info(request):
    if not request.user.is_authenticated:
        return JsonResponse(
            {'code': 401, 'message': 'Authentication required. Please login.'},
            status=401,
        )

    response_data = success_payload()
    response_data['data'] = build_user_info(request.user)
    return JsonResponse(response_data)
