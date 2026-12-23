"""全局登录拦截：/api/ 与 /benchmark/ 下的接口默认要求已登录（Session 或 API Token）。

采用"白名单 + 受保护前缀"的方式：
- 命中公开规则的请求直接放行；
- 不在受保护前缀下的路径（例如 Mock 兜底路径）也放行；
- 其余请求未登录时返回 JSON 401（而不是重定向到登录页，前端据此跳转）。

这里只管"是否登录"，"能不能做"由各视图调用 app.permissions 判断。
"""

import re

from django.http import JsonResponse

PUBLIC_PATH_PATTERNS = [
    r'^/$',
    r'^/static/',
    r'^/media/',
    r'^/health$',
    r'^/prometheus$',
    r'^/metrics$',
    r'^/favicon\.ico$',
    r'^/pfa/',
]

PROTECTED_PREFIXES = (
    '/api/',
    '/benchmark/',
)


def _is_public_path(path, method):
    # CORS 预检请求不带 Cookie，必须放行，否则浏览器跨域调用全部失败。
    if method == 'OPTIONS':
        return True
    # Django Admin 有自己的登录页和权限体系。
    if path.startswith('/admin/'):
        return True
    if method == 'POST' and path == '/api/user/login':
        return True
    if method == 'POST' and path == '/api/user/logout':
        return True
    for pattern in PUBLIC_PATH_PATTERNS:
        if re.match(pattern, path):
            return True
    # 非 /api/、/benchmark/ 的路径（Mock 兜底等）一律公开。
    if not path.startswith(PROTECTED_PREFIXES):
        return True
    return False


class LoginRequiredMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if _is_public_path(request.path, request.method):
            return self.get_response(request)
        if request.user.is_authenticated:
            return self.get_response(request)
        return JsonResponse(
            {'code': 401, 'message': 'Authentication required. Please login.'},
            status=401,
        )
