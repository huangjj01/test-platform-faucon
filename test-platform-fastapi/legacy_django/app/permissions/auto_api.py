"""接口自动化模块的角色权限（RBAC）与团队数据隔离。

角色模型（详见 docs/auto-api-permissions.md）：

    平台管理员  user.is_superuser        看/改/执行所有团队的用例，可审批任意申请
    测试        UserProfile.role=tester  本团队用例的增删改查 + 直接执行
    测试 Owner  tester + is_team_owner   额外可审批本团队的执行申请
    开发        UserProfile.role=developer  只能查看本团队用例，执行需提交申请

数据隔离：非管理员只能访问 ``team_id == 自己 profile.team_id`` 的数据，
统一通过 ``cases_queryset`` / ``get_team_case`` 取数，视图里不要直接 AutoApiInfo.objects.filter。

约定：权限函数在用户缺少 UserProfile 时抛 ProfileNotConfigured，
视图捕获后返回 403 "User profile not configured."。
"""

from django.http import JsonResponse

from app.models import AutoApiInfo, Team, UserProfile
from app.views.responses import fail_payload


class PermissionDenied(Exception):
    def __init__(self, message='Permission denied.'):
        self.message = message
        super().__init__(message)


class ProfileNotConfigured(PermissionDenied):
    def __init__(self):
        super().__init__('User profile not configured.')


class CaseNotFound(Exception):
    """用例不存在，或存在但属于其它团队（对外统一表现为 404，不泄露存在性）。"""
    pass


def is_platform_admin(user):
    return user.is_authenticated and user.is_superuser


def get_profile(user):
    """取 UserProfile，没有则返回 None（不抛异常）。管理员可以没有 profile。"""
    if not user.is_authenticated:
        return None
    if is_platform_admin(user):
        return getattr(user, 'profile', None)
    try:
        return user.profile
    except UserProfile.DoesNotExist:
        return None


def require_profile(user):
    """非管理员必须有 profile，否则抛 ProfileNotConfigured；管理员返回 None。"""
    if is_platform_admin(user):
        return None
    profile = get_profile(user)
    if profile is None:
        raise ProfileNotConfigured()
    return profile


def resolve_role(user):
    if is_platform_admin(user):
        return 'admin'
    profile = require_profile(user)
    return profile.role


def resolve_team(user):
    """返回用户所属团队；管理员不属于任何团队，返回 None。"""
    if is_platform_admin(user):
        return None
    profile = require_profile(user)
    return profile.team


def can_view_cases(user):
    if is_platform_admin(user):
        return True
    profile = require_profile(user)
    return profile.role in (UserProfile.ROLE_DEVELOPER, UserProfile.ROLE_TESTER)


def can_mutate_cases(user):
    """新增/修改/删除用例：仅管理员和测试。"""
    if is_platform_admin(user):
        return True
    profile = require_profile(user)
    return profile.role == UserProfile.ROLE_TESTER


def can_execute_direct(user):
    """直接执行（不走审批）的权限与改用例一致：管理员和测试。"""
    return can_mutate_cases(user)


def can_submit_execute_request(user):
    """提交执行申请：仅开发。管理员和测试可以直接执行，不需要申请。"""
    if is_platform_admin(user):
        return False
    profile = require_profile(user)
    return profile.role == UserProfile.ROLE_DEVELOPER


def can_review_execute_request(user):
    """审批执行申请：管理员，或本团队的测试 Owner。"""
    if is_platform_admin(user):
        return True
    profile = require_profile(user)
    return profile.role == UserProfile.ROLE_TESTER and profile.is_team_owner


def cases_queryset(user):
    """当前用户可见的用例集合：管理员全部，其他人只看本团队。"""
    if is_platform_admin(user):
        return AutoApiInfo.objects.all()
    profile = require_profile(user)
    return AutoApiInfo.objects.filter(team_id=profile.team_id)


def get_team_case(user, name):
    """按名称取当前用户可见的用例，不可见或不存在都抛 CaseNotFound。

    用例名只在团队内唯一（unique_together team+name），管理员按名查找时
    若多个团队重名，返回的是 queryset 中的第一条。
    """
    case = cases_queryset(user).filter(name=name).first()
    if case is None:
        raise CaseNotFound(name)
    return case


def resolve_team_for_write(user, data=None):
    """决定新建/更新用例时写入哪个团队。

    - 管理员：使用请求体里的 team_id；未传则落到 id 最小的团队。
    - 测试：固定为自己的团队（忽略请求体里的 team_id，防止越权写入其它团队）。
    - 开发：抛 PermissionDenied。
    """
    if is_platform_admin(user):
        team_id = (data or {}).get('team_id')
        if team_id:
            return Team.objects.get(id=team_id)
        return Team.objects.order_by('id').first()
    profile = require_profile(user)
    if not can_mutate_cases(user):
        raise PermissionDenied('开发仅可查看与申请执行。')
    return profile.team


def permission_denied_response(message='Permission denied.'):
    payload = fail_payload()
    payload['message'] = message
    return JsonResponse(payload, status=403)


def case_not_found_response():
    payload = fail_payload()
    payload['message'] = 'Case not found.'
    return JsonResponse(payload, status=404)


def profile_not_configured_response():
    return permission_denied_response('User profile not configured.')
