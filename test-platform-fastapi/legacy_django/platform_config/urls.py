"""Root URL configuration.

路由按顺序匹配，顺序很重要：
- /api/、/benchmark/ 下是平台自身接口（需要登录，见 LoginRequiredMiddleware）。
- /pfa/ 和最后的 ``^.+`` 兜底都交给 Mock 服务：任何未被前面规则命中的路径，
  都会去 MockApiInfo 表里按 path 查找预设响应。因此新增平台路由必须写在兜底规则之前。
"""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, re_path

from app.metrics import metrics_view
from app.urls import auth_urls, auto_api_urls, benchmark_urls, consul_urls, mock_api_admin_urls, mock_api_public_urls, ui_auto_urls


def health(_request):
    """存活探针（K8s liveness/readiness）。只说明进程能响应，不检查 DB/Redis。"""
    return JsonResponse({
        'code': 200,
        'message': 'ok',
        'infra_mode': getattr(settings, 'INFRA_MODE', 'standalone'),
    })


def root(_request):
    return JsonResponse({
        'code': 200,
        'message': 'test-platform',
        'services': ['api-auto', 'benchmark', 'mock', 'ui-auto'],
    })


urlpatterns = [
    re_path(r'^admin/', admin.site.urls),
    re_path(r'^health$', health),
    # 历史探针地址，保留为 health 的别名；Prometheus 抓取用 /metrics。
    re_path(r'^prometheus$', health),
    re_path(r'^metrics$', metrics_view),
    # 各组 urlpatterns 共享 /api/ 前缀，路径互不重叠。
    re_path(r'^api/', include(auth_urls)),
    re_path(r'^api/', include(auto_api_urls)),
    re_path(r'^api/', include(ui_auto_urls)),
    re_path(r'^api/', include(consul_urls)),
    re_path(r'^api/mock/', include(mock_api_admin_urls)),
    re_path(r'^benchmark/', include(benchmark_urls)),
    # /pfa/* 是公开的 Mock 入口（免登录）。
    re_path(r'^pfa/', include(mock_api_public_urls)),
    re_path(r'^$', root),
    # 兜底：其余任意路径也按 Mock 处理（必须放最后）。
    re_path(r'^.+', include(mock_api_public_urls)),
]

if settings.DEBUG:
    urlpatterns = static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT) + urlpatterns
