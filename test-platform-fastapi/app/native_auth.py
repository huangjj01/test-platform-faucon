"""Session and password authentication for the Django-free runtime."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time

from fastapi import HTTPException, Request
from sqlalchemy import select

from app.config import settings
from app.models.native import AuthUser, Team, UserProfile
from app.native_db import SessionLocal

_memory_sessions = {}


class _MemoryRedis:
    def setex(self, key, ttl, value):
        _memory_sessions[key] = (time.time() + int(ttl), value)

    def get(self, key):
        item = _memory_sessions.get(key)
        if not item:
            return None
        expires_at, value = item
        if expires_at < time.time():
            _memory_sessions.pop(key, None)
            return None
        return value

    def expire(self, key, ttl):
        item = _memory_sessions.get(key)
        if not item:
            return False
        _memory_sessions[key] = (time.time() + int(ttl), item[1])
        return True

    def delete(self, key):
        return 1 if _memory_sessions.pop(key, None) is not None else 0

    def ping(self):
        return True


def _session_backend():
    url = (settings.redis_url or '').strip()
    if not url or url.startswith('memory:'):
        return _MemoryRedis()
    try:
        import redis
        client = redis.Redis.from_url(url, decode_responses=True)
        client.ping()
        return client
    except Exception:
        if settings.run_env == 'local' or settings.infra_mode == 'standalone':
            return _MemoryRedis()
        raise RuntimeError('Redis session backend unavailable')


_redis = _session_backend()


def _b64(raw):
    return base64.b64encode(raw).decode().rstrip('=')


def verify_password(password, encoded):
    if not encoded or not encoded.startswith('pbkdf2_sha256$'):
        return False
    try:
        _, iterations, salt, digest = encoded.split('$', 3)
    except ValueError:
        return False
    calc = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), int(iterations))
    return hmac.compare_digest(_b64(calc), digest.rstrip('='))


def hash_password(password, iterations=600000, salt=None):
    salt = salt or secrets.token_hex(8)
    calc = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), int(iterations))
    return f'pbkdf2_sha256${iterations}${salt}${base64.b64encode(calc).decode()}'


def _user_payload(db, user):
    profile = db.scalar(select(UserProfile).where(UserProfile.user_id == user.id))
    team = db.get(Team, profile.team_id) if profile else None
    role = 'admin' if user.is_superuser else (profile.role if profile else '')
    roles = ['admin'] if user.is_superuser else ([profile.role] if profile else ['viewer'])
    return {
        'id': user.id,
        'username': user.username,
        'role': role,
        'roles': roles,
        'is_team_owner': bool(profile and profile.is_team_owner),
        'team_id': profile.team_id if profile else None,
        'team_name': team.name if team else '',
        'is_superuser': bool(user.is_superuser),
        'is_staff': bool(user.is_staff),
    }


def login(username, password):
    with SessionLocal() as db:
        user = db.scalar(select(AuthUser).where(AuthUser.username == username))
        if not user or not user.is_active or not verify_password(password, user.password):
            return None
        payload = _user_payload(db, user)
    token = secrets.token_urlsafe(32)
    _redis.setex(f'tp:session:{token}', settings.session_ttl, json.dumps(payload, default=str))
    return token, payload


def logout_token(token):
    if token:
        _redis.delete(f'tp:session:{token}')


def _load_session(token):
    if not token:
        return None
    raw = _redis.get(f'tp:session:{token}')
    if not raw:
        return None
    _redis.expire(f'tp:session:{token}', settings.session_ttl)
    return json.loads(raw)


def current_user(request: Request):
    token = (
        request.cookies.get(settings.session_cookie)
        or request.cookies.get('tp_session')
        or request.headers.get('X-Session-Token')
    )
    user = _load_session(token)
    if user:
        user['auth'] = 'session'
        request.state.api_token = None
        return user

    auth = request.headers.get('Authorization') or ''
    if auth.startswith('Bearer '):
        from app.native_token import authenticate_bearer
        bearer_user = authenticate_bearer(auth[7:].strip())
        if bearer_user:
            request.state.api_token = bearer_user.get('api_token')
            return bearer_user

    raise HTTPException(401, 'Authentication required. Please login.')


def session_token_from_request(request: Request):
    return (
        request.cookies.get(settings.session_cookie)
        or request.cookies.get('tp_session')
        or request.headers.get('X-Session-Token')
    )
