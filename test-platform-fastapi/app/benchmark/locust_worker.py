"""通知一台 Locust Agent 作为 worker 连到 master。set_master 写入的 query 参数名是 host。"""

from app.common.api_request import ApiRequest
class LocustWorkerRequest(ApiRequest):
    def __init__(self, host):
        host = 'http://' + host + ':8113'
        ApiRequest.__init__(self, request_path='/benchmark/worker',
                            host=host, method="GET", body_params={})

    def set_name(self, name):
        self.add_query_param('name', name)
    def set_file(self, file):
        self.add_query_param('file', file)

    def set_master(self, master):
        self.add_query_param('host', master)
    def set_biz_name(self, biz_name):
        self.add_query_param('biz_name', biz_name)
