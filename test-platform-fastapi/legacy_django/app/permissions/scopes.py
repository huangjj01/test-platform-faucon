"""API Token 的 scope（权限范围）校验。

两层权限叠加，必须同时满足：
1. 角色权限（app.permissions.auto_api）：用户本身能不能做这件事；
2. Token scope（本模块）：这个 token 被授权做哪些事。

Session 登录（浏览器）的请求没有 api_token，scope 校验恒为通过，只看角色。
所以 scope 只能"收窄"权限，不能让 developer 通过 token 获得 tester 的能力。
"""

from django.http import JsonResponse

from app.views.responses import fail_payload

SCOPE_CASE_READ = 'case:read'
SCOPE_CASE_WRITE = 'case:write'
SCOPE_CASE_DELETE = 'case:delete'
SCOPE_CASE_EXECUTE = 'case:execute'
# mock:* / bench:* 目前只定义未校验：Mock 和压测视图没有调用 require_scope，
# 任何有效 token 都能调用这些接口。
SCOPE_MOCK_WRITE = 'mock:write'
SCOPE_BENCH_EXECUTE = 'bench:execute'
SCOPE_UI_READ = 'ui:read'
SCOPE_UI_WRITE = 'ui:write'
SCOPE_UI_EXECUTE = 'ui:execute'

# 建议值，供创建 token 时参考；代码中目前没有自动套用。
DEFAULT_DEVELOPER_SCOPES = [SCOPE_CASE_READ]
DEFAULT_TESTER_SCOPES = [
    SCOPE_CASE_READ,
    SCOPE_CASE_WRITE,
    SCOPE_CASE_EXECUTE,
    SCOPE_MOCK_WRITE,
]


class ScopeDenied(Exception):
    def __init__(self, scope):
        self.scope = scope
        super().__init__(f'Missing scope: {scope}')


def get_api_token(request):
    return getattr(request, 'api_token', None)


def token_has_scope(request, scope):
    """判断当前请求是否具备 scope。支持 ``case:*`` / ``bench:*`` / ``mock:*`` / ``ui:*`` 通配。"""
    token = get_api_token(request)
    # 非 token 请求（Session 登录）不受 scope 限制。
    if token is None:
        return True
    scopes = token.scope_list()
    if scope in scopes:
        return True
    if scope.startswith('case:') and 'case:*' in scopes:
        return True
    if scope.startswith('bench:') and 'bench:*' in scopes:
        return True
    if scope.startswith('mock:') and 'mock:*' in scopes:
        return True
    if scope.startswith('ui:') and 'ui:*' in scopes:
        return True
    return False


def require_scope(request, scope):
    """不具备 scope 时抛 ScopeDenied，由视图捕获后转为 403。"""
    if not token_has_scope(request, scope):
        raise ScopeDenied(scope)


def scope_denied_response(scope):
    payload = fail_payload()
    payload['message'] = f'Missing scope: {scope}'
    return JsonResponse(payload, status=403)
