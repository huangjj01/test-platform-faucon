"""API Token 认证中间件：给 Agent / CI / CLI 用的无 Cookie 认证方式。

请求头 ``Authorization: Bearer tp_xxx`` 校验通过后：
- ``request.user`` 被替换为 Token 所属用户（后续权限判断与 Session 登录完全一致）；
- ``request.api_token`` 指向 ApiToken 记录，供 permissions.scopes 做 scope 二次限制。

Token 无效时不在这里拒绝，而是保持原 request.user（通常是匿名用户），
交给后面的 LoginRequiredMiddleware 返回 401。
"""

from app.auth_api_token import authenticate_bearer


class BearerTokenMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        auth = request.META.get('HTTP_AUTHORIZATION') or ''
        if auth.startswith('Bearer '):
            token = auth[7:].strip()
            api_token = authenticate_bearer(token)
            if api_token is not None:
                request.user = api_token.user
                request.api_token = api_token
            # 注意：带了 Bearer 但校验失败时不会设置 request.api_token，
            # 下游统一用 getattr(request, 'api_token', None) 读取。
        else:
            request.api_token = None
        return self.get_response(request)
