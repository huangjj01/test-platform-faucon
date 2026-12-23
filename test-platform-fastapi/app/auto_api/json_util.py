"""JSON 进出的两个小工具。

用例的 headers/query/body 在库里是 TextField：读出来用 ``parse_maybe_json``，
写报告时用 ``dumps_json``（能处理 datetime、Decimal、UUID、bytes）。
解析失败时返回调用方给的 default，不抛异常。
"""

import json
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID


def parse_maybe_json(value, default=None):
    """能解析就解析。空串、非法 JSON、非字符串都返回 default（默认空 dict）。"""
    if value is None or value == '':
        return default if default is not None else {}
    if isinstance(value, (dict, list)):
        return value
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (TypeError, ValueError):
            return default if default is not None else {}
    return default if default is not None else {}


def _json_default(value):
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, bytes):
        return value.decode('utf-8', errors='replace')
    return str(value)


def dumps_json(value):
    """ensure_ascii=False，日期、Decimal、UUID、bytes 转成字符串，避免执行报告写库失败。"""
    return json.dumps(value, ensure_ascii=False, default=_json_default)
