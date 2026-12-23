"""通知一台 Locust Agent 作为 master 启动。固定端口 8113，路径 /benchmark/master。"""

from app.common.api_request import ApiRequest
class LocustMasterRequest(ApiRequest):
    def __init__(self, host):
        host = 'http://' + host + ':8113'
        ApiRequest.__init__(self, request_path='/benchmark/master',
                            host=host, method="GET", body_params={})

    def set_name(self, name):
        self.add_query_param('name', name)
    def set_biz_name(self, biz_name):
        self.add_query_param('biz_name', biz_name)
    def set_file(self, file):
        self.add_query_param('file', file)
