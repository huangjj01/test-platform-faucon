"""接口自动化的 URL，全部挂在 /api/ 下。执行申请、校验、运行记录用 autoApi/ 前缀，
用例增删改查沿用旧路径（addApiCase、exeTesting 等），前端不用改。
"""

from django.urls import re_path

from app.views import (
    auto_api_agent_views,
    auto_api_draft_views,
    auto_api_execute_request_views,
    auto_api_review_views,
    auto_api_views,
)

urlpatterns = [
    re_path(r'^addApiCase$', auto_api_views.add_case),
    re_path(r'^getApiCaseList$', auto_api_views.ApiCaseListView.as_view()),
    re_path(r'^delApiCase$', auto_api_views.delete_case),
    re_path(r'^exeTesting$', auto_api_views.execute_cases),
    re_path(r'^stopTesting$', auto_api_views.stop_scheduled_job),
    re_path(r'^singleInterfaceTest$', auto_api_views.execute_single_case),
    re_path(r'^autoApi/executeRequest$', auto_api_execute_request_views.submit_execute_request),
    re_path(r'^autoApi/executeRequests$', auto_api_execute_request_views.list_execute_requests),
    re_path(r'^autoApi/executeRequest/review$', auto_api_execute_request_views.review_execute_request),
    re_path(r'^autoApi/executeRequest/cancel$', auto_api_execute_request_views.cancel_execute_request),
    re_path(r'^autoApi/validateCase$', auto_api_agent_views.validate_case),
    re_path(r'^autoApi/reviewSkills$', auto_api_review_views.list_skills),
    re_path(r'^autoApi/reviewCases$', auto_api_review_views.list_review_cases),
    re_path(r'^autoApi/generateReviewCases$', auto_api_review_views.generate_review_cases),
    re_path(r'^autoApi/reviewCase$', auto_api_review_views.update_review_case),
    re_path(r'^autoApi/reviewCase/decision$', auto_api_review_views.decide_review_case),
    re_path(r'^autoApi/generateCaseDraft$', auto_api_draft_views.generate_case_draft),
    re_path(r'^autoApi/run/(?P<run_id>\d+)$', auto_api_agent_views.get_run),
    re_path(r'^admin/token/create$', auto_api_agent_views.create_token),
    re_path(r'^admin/tokens$', auto_api_agent_views.list_tokens),
    re_path(r'^admin/token/revoke$', auto_api_agent_views.revoke_token),
]
