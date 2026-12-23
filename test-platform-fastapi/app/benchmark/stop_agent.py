"""让 Kafka Agent 停止当前发送。POST http://{host}:8080/api/v1/sendStop。"""

from app.common.api_request import ApiRequest
class KafkaStopRequest(ApiRequest):
    def __init__(self, host):
        host = 'http://' + host + ':8080'
        ApiRequest.__init__(self, request_path='/api/v1/sendStop',
                            host=host, method="POST", body_params={})
