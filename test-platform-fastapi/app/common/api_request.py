"""发往压测 Agent / Consul 的请求描述。子类在 __init__ 里写死 host、端口和路径，
再用 set_* 往 query 或 body 里填参数。真正发出去是 RequestClient.execute。

注意：get_headers 在 header 为空时会顺便写入默认 JSON 头，调用两次结果不同。
"""


class ApiRequest():
    def __init__(self, request_path, host, headers=None, method=None, query_params=None, body_params=None):
        self._params = query_params or {}
        self._method = method
        self._header = headers
        self._body_params = body_params
        self._url = self.montage_url(host, request_path)
    def set_host(self, host):
        self._host = host
    def get_host(self):
        return self._host
    def add_query_param(self, k, v):
        self._params[k] = v
    def get_query_params(self):
        return self._params
    def add_body_params(self, k, v):
        self._body_params[k] = v
    def get_body_params(self):
        return self._body_params
    def get_method(self):
        return self._method
    def set_method(self, method):
        self._method = method
    def get_headers(self):
        if not self._header:
            self._header = {'Connection': 'Keep-Alive', 'Content-Type': 'application/json'}
            return self._header
        return self._header
    def set_headers(self, headers):
        self._header = headers
    def add_header(self, k, v):
        self._header[k] = v
    def get_request_path(self):
        return self._request_path
    def montage_url(self, host, path):
        return host + path
    def get_url(self):
        return self._url
