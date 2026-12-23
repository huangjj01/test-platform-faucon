"""OpenAI 兼容的 chat/completions 客户端，只负责把 messages 收成一个 JSON 对象。

不含用例字段。超时、非 2xx、响应不是 JSON 都抛 ``LlmError``，detail 只放状态码或异常类型。
网关不支持 ``response_format`` 时（400 且正文提到该字段）去掉后再请求一次。
"""

import json
import logging
import re

import requests
from app.config import settings

logger = logging.getLogger(__name__)

_FENCE = re.compile(r'^```(?:json)?\s*|\s*```$', re.I)


class LlmError(Exception):
    def __init__(self, detail):
        self.detail = str(detail)[:80]
        super().__init__(self.detail)


def configured():
    """三项都有值才允许生成。"""
    return bool(
        getattr(settings, 'LLM_BASE_URL', '').strip()
        and getattr(settings, 'LLM_API_KEY', '').strip()
        and getattr(settings, 'LLM_MODEL', '').strip()
    )


def complete(messages):
    """返回模型输出的 JSON 对象。失败抛 ``LlmError``。"""
    payload = {
        'model': settings.LLM_MODEL,
        'temperature': 0.2,
        'response_format': {'type': 'json_object'},
        'messages': messages,
    }
    response = _post(dict(payload))
    if (
        response.status_code == 400
        and 'response_format' in (response.text or '').lower()
    ):
        fallback = dict(payload)
        fallback.pop('response_format', None)
        response = _post(fallback)
    if response.status_code < 200 or response.status_code >= 300:
        raise LlmError(response.status_code)
    return _parse_completion(response)


def _post(payload):
    url = settings.LLM_BASE_URL.rstrip('/') + '/chat/completions'
    timeout = (10, int(getattr(settings, 'LLM_TIMEOUT_SECONDS', 60) or 60))
    try:
        return requests.post(
            url,
            headers={
                'Authorization': 'Bearer ' + settings.LLM_API_KEY,
                'Content-Type': 'application/json',
            },
            json=payload,
            timeout=timeout,
        )
    except requests.Timeout:
        logger.warning('LLM request failed: timeout')
        raise LlmError('timeout')
    except requests.RequestException as exc:
        detail = type(exc).__name__
        logger.warning('LLM request failed: %s', detail)
        raise LlmError(detail)


def _parse_completion(response):
    try:
        body = response.json()
    except ValueError:
        raise LlmError('invalid_json')
    try:
        content = body['choices'][0]['message']['content']
    except (KeyError, IndexError, TypeError):
        raise LlmError('invalid_response')
    if isinstance(content, dict):
        return content
    if not isinstance(content, str):
        raise LlmError('invalid_json')
    try:
        parsed = json.loads(_FENCE.sub('', content.strip()))
    except ValueError:
        raise LlmError('invalid_json')
    if not isinstance(parsed, dict):
        raise LlmError('invalid_json')
    return parsed
