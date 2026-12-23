from django.urls import re_path

from app.views import mock_views

urlpatterns = [
    re_path(r'^mockApiInfo/add$', mock_views.add_mock_api),
    re_path(r'^mockApiInfo/del$', mock_views.del_mock_api),
    re_path(r'^getMockApiInfo$', mock_views.MockApiListView.as_view()),
]
