from django.urls import re_path

from app.views import consul_views

urlpatterns = [
    re_path(r'^consul/status$', consul_views.consul_status),
    re_path(r'^consul/register$', consul_views.consul_register),
    re_path(r'^consul/deregister$', consul_views.consul_deregister),
]
