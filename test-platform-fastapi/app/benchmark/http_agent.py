"""旧的 HTTP Agent 协议：GET http://{host}:8112/benchmark/exec。

当前 HTTP 压测已经改成 job_runner 里的一次性 wrk2 容器，这条路径没有被调用，
保留是因为 Agent 侧的接口还在，排查历史部署时用得上。
"""

from app.common.api_request import ApiRequest
class HttpBenchRequest(ApiRequest):
    def __init__(self, host):
        host = 'http://' + host + ':8112'
        ApiRequest.__init__(self, request_path='/benchmark/exec',
                            host=host, method="GET", body_params={})

    def set_name(self, name):
        self.add_query_param('name', name)
    def set_threads(self, threads):
        self.add_query_param('threads', threads)
    def set_duration(self, duration):
        self.add_query_param('duration', duration)
    def set_connections(self, connections):
        self.add_query_param('connections', connections)
    def set_qps(self, qps):
        self.add_query_param('qps', qps)
    def set_url(self, url):
        self.add_query_param('url', url)
    def set_t(self, t):
        self.add_query_param('t', str(t))