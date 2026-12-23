"""API Token create, list, revoke and Bearer authentication."""
from __future__ import annotations

import hashlib
import json
import secrets
from datetime import datetime

from sqlalchemy import select

from app.models.native import ApiToken, AuthUser, Team, UserProfile
from app.native_db import SessionLocal

TOKEN_PREFIX = 'tp_'

SCOPE_CASE_READ = 'case:read'
SCOPE_CASE_WRITE = 'case:write'
SCOPE_CASE_DELETE = 'case:delete'
SCOPE_CASE_EXECUTE = 'case:execute'


def hash_token(raw_token):
    return hashlib.sha256(raw_token.encode('utf-8')).hexdigest()


def generate_token_value():
    return TOKEN_PREFIX + secrets.token_urlsafe(32)


def scope_list(raw):
    try:
        parsed = json.loads(raw or '[]')
    except (TypeError, ValueError):
        return []
    if isinstance(parsed, list):
        return [str(item) for item in parsed]
    return []


def token_has_scope(token, scope):
    if token is None:
        return True
    scopes = token.get('scopes') if isinstance(token, dict) else scope_list(getattr(token, 'scopes', '[]'))
    if scope in scopes:
        return True
    prefix = scope.split(':', 1)[0]
    return f'{prefix}:*' in scopes


def create_api_token(user_id, name, scopes):
    raw = generate_token_value()
    with SessionLocal.begin() as db:
        user = db.get(AuthUser, user_id)
        if user is None:
            return None, None
        row = ApiToken(
            user_id=user.id,
            name=name,
            token_prefix=raw[:12],
            token_hash=hash_token(raw),
            scopes=json.dumps(list(scopes or []), ensure_ascii=False),
        )
        db.add(row)
        db.flush()
        payload = {
            'id': row.id,
            'name': row.name,
            'token': raw,
            'token_prefix': row.token_prefix,
            'scopes': scope_list(row.scopes),
            'user_id': user.id,
            'username': user.username,
        }
    return raw, payload


def list_api_tokens():
    with SessionLocal() as db:
        rows = db.scalars(select(ApiToken).order_by(ApiToken.created_at.desc()).limit(200)).all()
        data = []
        for row in rows:
            user = db.get(AuthUser, row.user_id)
            data.append({
                'id': row.id,
                'name': row.name,
                'token_prefix': row.token_prefix,
                'scopes': scope_list(row.scopes),
                'is_active': row.is_active,
                'user_id': row.user_id,
                'username': user.username if user else '',
                'last_used_at': row.last_used_at.isoformat() if row.last_used_at else None,
                'created_at': row.created_at.isoformat() if row.created_at else None,
            })
        return data


def revoke_api_token(token_id):
    with SessionLocal.begin() as db:
        row = db.get(ApiToken, token_id)
        if row is None:
            return False
        row.is_active = False
        return True


def authenticate_bearer(raw_token):
    if not raw_token or not raw_token.startswith(TOKEN_PREFIX):
        return None
    digest = hash_token(raw_token)
    with SessionLocal.begin() as db:
        row = db.scalar(select(ApiToken).where(ApiToken.token_hash == digest, ApiToken.is_active.is_(True)))
        if row is None:
            return None
        user = db.get(AuthUser, row.user_id)
        if user is None or not user.is_active:
            return None
        profile = db.scalar(select(UserProfile).where(UserProfile.user_id == user.id))
        team = db.get(Team, profile.team_id) if profile else None
        row.last_used_at = datetime.utcnow()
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
            'auth': 'token',
            'api_token': {
                'id': row.id,
                'scopes': scope_list(row.scopes),
                'user_id': row.user_id,
            },
        }
