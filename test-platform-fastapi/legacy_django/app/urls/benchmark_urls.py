"""压测 URL，挂在 /benchmark/ 下。addBenchmarkTesing 的拼写是历史路径，和前端保持一致。"""

from django.urls import re_path

from app.views import benchmark_views

urlpatterns = [
    re_path(r'^addBenchmarkTesing$', benchmark_views.add_benchmark_test),
    re_path(r'^getBenchmarkTestings$', benchmark_views.BenchmarkCaseListView.as_view()),
    re_path(r'^execTesting$', benchmark_views.execute_benchmark),
    re_path(r'^delTesting$', benchmark_views.delete_benchmark),
    re_path(r'^terminateTesting$', benchmark_views.terminate_testing),
    re_path(r'^getBenchmarkHostList$', benchmark_views.get_benchmark_host_list),
    re_path(r'^getHostListGo$', benchmark_views.get_benchmark_host_go),
    re_path(r'^locustHost$', benchmark_views.get_benchmark_host_locust),
    re_path(r'^getBenchType$', benchmark_views.get_bench_type),
    re_path(r'^uploadFile$', benchmark_views.upload_file),
    re_path(r'^expansion$', benchmark_views.expansion),
    re_path(r'^getResult$', benchmark_views.get_benchmark_result),
    re_path(r'^addBiz$', benchmark_views.add_biz),
    re_path(r'^getBizList$', benchmark_views.get_biz_list),
    re_path(r'^getBenchmarkBusinessCfg$', benchmark_views.BenchmarkConfigListView.as_view()),
    re_path(r'^delBenchmarkBusinessCfg$', benchmark_views.del_benchmark_business_cfg),
    re_path(r'^sendStop$', benchmark_views.send_stop),
]
