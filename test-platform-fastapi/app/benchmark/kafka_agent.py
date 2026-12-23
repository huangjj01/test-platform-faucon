"""Kafka 压测 Agent 的请求。Agent 固定在 http://{host}:8080/api/v1/sendMsg。

count 映射成 numberofcycles，thread_ops 映射成 numberOfThreadsps，字段名以 Agent 为准。
"""

from app.common.api_request import ApiRequest
class KafkaBenchRequest(ApiRequest):
    def __init__(self, host):
        host = 'http://' + host + ':8080'
        ApiRequest.__init__(self, request_path='/api/v1/sendMsg',
                            host=host, method="POST", body_params={})

    def set_topic(self, topic):
        self.add_body_params('topic', topic)
    def set_key(self, key):
        self.add_body_params('key', key)
    # def set_count(self, count):
    #     self.add_body_params('numberofcycles', int(count))
    def set_delay(self, delay):
        self.add_body_params('delay', int(delay))
    def set_numberofcycles(self, count):
        self.add_body_params('numberofcycles', int(count))
    def set_msg(self, msg):
        self.add_body_params('msg', msg)
    def set_headers(self, headers):
        self.add_body_params('headers', headers)
    def set_thread_ops(self, thread_ops):
        self.add_body_params('numberOfThreadsps', int(thread_ops))
