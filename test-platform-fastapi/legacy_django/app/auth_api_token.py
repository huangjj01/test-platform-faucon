"""API Token 的生成与校验。

Token 格式：``tp_`` + 43 位 URL-safe 随机串。数据库只存：
- ``token_hash``：完整 token 的 SHA-256，用于校验（明文只在创建时返回一次）；
- ``token_prefix``：前 12 个字符，便于在列表里辨认是哪个 token。

因为 token 本身是高熵随机串，用无盐 SHA-256 即可，不需要 bcrypt 这类慢哈希。
"""

import hashlib
import json
import secrets

from django.utils import timezone

from app.models import ApiToken

TOKEN_PREFIX = 'tp_'


def hash_token(raw_token):
    return hashlib.sha256(raw_token.encode('utf-8')).hexdigest()


def generate_token_value():
    return TOKEN_PREFIX + secrets.token_urlsafe(32)


def create_api_token(user, name, scopes):
    """创建 token，返回 ``(明文 token, ApiToken 行)``。调用方负责把明文交给用户。"""
    raw = generate_token_value()
    row = ApiToken.objects.create(
        user=user,
        name=name,
        token_prefix=raw[:12],
        token_hash=hash_token(raw),
        scopes=json.dumps(list(scopes or []), ensure_ascii=False),
    )
    return raw, row


def authenticate_bearer(raw_token):
    """校验明文 token，成功返回 ApiToken（已 select_related user），失败返回 None。"""
    # 前缀不对直接拒绝，省一次 DB 查询。
    if not raw_token or not raw_token.startswith(TOKEN_PREFIX):
        return None
    digest = hash_token(raw_token)
    try:
        row = ApiToken.objects.select_related('user').get(token_hash=digest, is_active=True)
    except ApiToken.DoesNotExist:
        return None
    # 用 update() 而不是 save()，避免并发请求互相覆盖其它字段，也不触发 auto_now。
    ApiToken.objects.filter(id=row.id).update(last_used_at=timezone.now())
    return row
