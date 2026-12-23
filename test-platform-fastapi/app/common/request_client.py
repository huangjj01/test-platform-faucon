"""把 ApiRequest 发出去。超时 30 秒，证书校验看 settings.REQUESTS_VERIFY。

200 且有 body 时优先按 JSON 解析，解析失败就返回文本。
其它状态码只打日志并返回状态码本身；连接失败返回 None。调用方要同时容忍这三种结果。
"""

import json
import logging

import requests
from app.config import settings

logger = logging.getLogger(__name__)


class RequestClient:
    @staticmethod
    def execute(request):
        url = request.get_url()
        query_params = request.get_query_params()
        body = request.get_body_params()
        method = request.get_method()
        headers = request.get_headers()
        verify = getattr(settings, 'REQUESTS_VERIFY', False)
        try:
            if method == 'POST':
                payload = json.dumps(body) if not isinstance(body, str) else body
                response = requests.post(
                    url=url, headers=headers, params=query_params, data=payload, verify=verify, timeout=30,
                )
            elif method == 'DELETE':
                response = requests.delete(url=url, headers=headers, params=query_params, timeout=30, verify=verify)
            else:
                response = requests.get(
                    url=url, headers=headers, params=query_params, data=body, verify=verify, timeout=30,
                )
        except requests.RequestException as exc:
            logger.exception('Remote request failed %s %s: %s', method, url, exc)
            return None

        if response.status_code == 200 and response.content:
            try:
                return response.json()
            except ValueError:
                return response.text
        logger.warning('Remote request %s %s returned %s', method, url, response.status_code)
        return response.status_code
