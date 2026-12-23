"""UI 自动化的 URL，全部挂在 /api/ui/ 下。"""

from django.urls import re_path

from app.views import ui_auto_views

urlpatterns = [
    re_path(r'^ui/projects$', ui_auto_views.projects),
    re_path(r'^ui/projects/(?P<project_id>\d+)$', ui_auto_views.project_detail),
    re_path(
        r'^ui/projects/(?P<project_id>\d+)/secrets/(?P<name>[A-Za-z_][A-Za-z0-9_]*)$',
        ui_auto_views.project_secret,
    ),
    re_path(r'^ui/projects/(?P<project_id>\d+)/storageState$', ui_auto_views.project_storage),
    re_path(r'^ui/cases$', ui_auto_views.cases),
    re_path(r'^ui/cases/(?P<case_id>\d+)$', ui_auto_views.case_detail),
    re_path(r'^ui/cases/(?P<case_id>\d+)/run$', ui_auto_views.run_case),
    re_path(r'^ui/validateCase$', ui_auto_views.validate_case),
    re_path(r'^ui/runs/(?P<run_id>\d+)$', ui_auto_views.run_detail),
    re_path(r'^ui/runs/(?P<run_id>\d+)/stop$', ui_auto_views.run_stop),
    re_path(r'^ui/runs/(?P<run_id>\d+)/files/(?P<path>.+)$', ui_auto_views.run_file),
]
