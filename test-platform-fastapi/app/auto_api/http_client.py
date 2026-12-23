"""用例步骤的 HTTP 客户端。超时 30 秒，证书校验由 settings.REQUESTS_VERIFY 决定。

返回值统一成 dict：``ok`` 为假表示没拿到响应（连接失败、超时），
``json`` 为 None 表示响应体不是 JSON。调用方用 ok / status_code 区分这两类失败。
body 不是字符串时按 JSON 序列化后放进 data，不会自动补 Content-Type。
"""

import json
import logging

import requests
from app.config import settings

logger = logging.getLogger(__name__)


class CaseHttpClient:
    def request(self, method, url, headers=None, params=None, body=None):
        """返回 ``{ok, status_code, json, error}``。网络异常时 ok=False；响应不是 JSON 时 json 为 None。"""
        verify = getattr(settings, 'REQUESTS_VERIFY', False)
        payload = body
        if payload is not None and not isinstance(payload, (str, bytes)):
            payload = json.dumps(payload)
        try:
            response = requests.request(
                method=(method or 'GET').upper(),
                url=url,
                headers=headers or {},
                params=params or None,
                data=payload,
                verify=verify,
                timeout=30,
            )
        except requests.RequestException as exc:
            logger.exception('HTTP request failed: %s', exc)
            return {
                'ok': False,
                'status_code': None,
                'json': None,
                'error': str(exc),
            }
        parsed = None
        try:
            parsed = response.json()
        except ValueError:
            parsed = None
        return {
            'ok': True,
            'status_code': response.status_code,
            'json': parsed,
            'error': None,
        }
