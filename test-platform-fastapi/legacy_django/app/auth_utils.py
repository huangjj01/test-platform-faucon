"""组装返回给前端的用户信息（登录接口和 /api/user/info 共用）。

前端用 ``roles`` 列表做菜单/按钮权限，
用 ``role`` / ``team_*`` / ``is_team_owner`` 做更细的展示判断。
"""

from app.models import UserProfile
from app.permissions.auto_api import get_profile, is_platform_admin


def resolve_roles(user):
    """返回前端路由用的角色列表。

    未配置 UserProfile 的普通用户给 ``viewer``，保证前端至少能渲染页面，
    但后端接口会因 ProfileNotConfigured 返回 403。
    """
    if is_platform_admin(user):
        return ['admin']
    profile = get_profile(user)
    if profile is None:
        return ['viewer']
    if profile.role == UserProfile.ROLE_TESTER:
        return ['tester']
    return ['developer']


def resolve_role(user):
    """返回单个角色字符串；未配置 profile 时为空串（与 resolve_roles 的 viewer 区分）。

    与 permissions.auto_api.resolve_role 不同：这里不抛 ProfileNotConfigured。
    """
    if is_platform_admin(user):
        return 'admin'
    profile = get_profile(user)
    if profile is None:
        return ''
    return profile.role


def build_user_info(user):
    roles = resolve_roles(user)
    role = resolve_role(user)
    profile = get_profile(user)
    team_id = profile.team_id if profile else None
    team_name = profile.team.name if profile and profile.team_id else ''
    is_team_owner = bool(profile and profile.is_team_owner)
    return {
        'roles': roles,
        'role': role,
        'team_id': team_id,
        'team_name': team_name,
        'is_team_owner': is_team_owner,
        'name': user.get_username(),
        # avatar / introduction 是前端模板要求的字段，平台暂不维护，返回空值占位。
        'avatar': '',
        'introduction': '',
    }
