"""接口响应体的几个固定形状。

平台自己的接口用 code=200/403 + message；Mock 管理接口沿用历史的 code=0/1 + msg。
HTTP 状态码和 body 里的 code 是两套：参数错误会同时把 HTTP 设为 400，body 里仍是 code=403。
"""


def success_payload():
    return {'code': 200, 'message': 'success'}


def fail_payload():
    return {'code': 403, 'message': 'failed'}


def mock_success_payload():
    return {'code': 0, 'msg': 'success'}


def mock_fail_payload():
    return {'code': 1, 'msg': 'failed'}
