"""同步旧业务的请求边界。路由由 FastAPI 选择，沿用原有 Session、Token 和权限检查。"""
from io import BytesIO
from types import SimpleNamespace

from django.conf import settings
from django.core.handlers.asgi import ASGIRequest
from django.core.handlers.exception import convert_exception_to_response
from django.db import close_old_connections
from django.utils.module_loading import import_string
from fastapi import Request, Response
from starlette.concurrency import run_in_threadpool
from starlette.responses import StreamingResponse
from starlette.background import BackgroundTask


def wrap(view, route):
    def dispatch(request):
        args = {k: v for k, v in request.scope["path_params"].items() if k != "mock_path"}
        for mw in checks:
            denial = mw(request, view, (), args)
            if denial is not None:
                return denial
        response = view(request, **args)
        if hasattr(response, "render"):
            response.render()
        return response

    checks = []
    handler = convert_exception_to_response(dispatch)
    for name in reversed(settings.MIDDLEWARE):
        middleware = import_string(name)(handler)
        if hasattr(middleware, "process_view"):
            checks.insert(0, middleware.process_view)
        handler = convert_exception_to_response(middleware)

    def invoke(scope, body):
        close_old_connections()
        try:
            req = ASGIRequest(scope, BytesIO(body))
            req.resolver_match = SimpleNamespace(route=route, view_name=view.__name__)
            result = handler(req)
            if result.streaming:
                response = StreamingResponse(iter(result), status_code=result.status_code,
                                             background=BackgroundTask(result.close))
            else:
                response = Response(result.content, status_code=result.status_code)
                result.close()
            response.headers.update(dict(result.items()))
            for cookie in result.cookies.values():
                response.headers.append("set-cookie", cookie.OutputString())
            return response
        finally:
            close_old_connections()

    async def endpoint(request: Request):
        return await run_in_threadpool(invoke, request.scope, await request.body())

    endpoint.__name__ = view.__name__
    return endpoint
