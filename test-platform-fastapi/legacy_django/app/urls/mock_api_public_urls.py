"""公开 Mock。被 include 两次：/pfa/ 前缀一次，根路由兜底一次。正则 ^.*$ 会吃掉剩余全部路径。"""

from django.urls import re_path

from app.views import mock_views

urlpatterns = [
    re_path(r'^.*$', mock_views.serve_mock),
]
