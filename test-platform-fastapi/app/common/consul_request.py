"""用 HTTP 直接查 Consul 的健康实例（/v1/health/service/{name}）。

当前服务发现走的是 python-consul 客户端（ConsulClient.list_healthy_addresses），
这个请求类没有被调用，留作不引入 consul 库时的替代实现。
"""

from app.common.api_request import ApiRequest


class ConsulRequest(ApiRequest):
    def __init__(self, consul_host, service_name, consul_path='/v1/health/service/'):
        self.path = consul_path + service_name
        ApiRequest.__init__(
            self,
            request_path=self.path,
            host=consul_host,
            method='GET',
            query_params={},
        )

    def set_dc(self, dc):
        self.add_query_param('dc', dc)
