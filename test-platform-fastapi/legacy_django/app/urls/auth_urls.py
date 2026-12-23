from django.urls import re_path

from app.views import auth_views

urlpatterns = [
    re_path(r'^user/login$', auth_views.login_view),
    re_path(r'^user/logout$', auth_views.logout_view),
    re_path(r'^user/info$', auth_views.get_user_info),
]
