from django.contrib.auth.models import User

from app.models import Team, UserProfile


def get_or_create_default_team():
    team, _created = Team.objects.get_or_create(
        code='default',
        defaults={'name': '默认团队'},
    )
    return team


def ensure_user_profile(user, role=UserProfile.ROLE_TESTER, team=None, is_team_owner=False):
    team = team or get_or_create_default_team()
    profile, created = UserProfile.objects.get_or_create(
        user=user,
        defaults={
            'team': team,
            'role': role,
            'is_team_owner': is_team_owner,
        },
    )
    if not created:
        updated = []
        if profile.team_id != team.id:
            profile.team = team
            updated.append('team')
        if profile.role != role:
            profile.role = role
            updated.append('role')
        if profile.is_team_owner != is_team_owner:
            profile.is_team_owner = is_team_owner
            updated.append('is_team_owner')
        if updated:
            profile.save(update_fields=updated + ['updated_time'])
    if is_team_owner:
        UserProfile.objects.filter(team=team, is_team_owner=True).exclude(user=user).update(is_team_owner=False)
        team.owner = user
        team.save(update_fields=['owner'])
    return profile


def create_team_member(username, password, team, role=UserProfile.ROLE_TESTER, is_team_owner=False):
    user = User.objects.create_user(username=username, password=password)
    ensure_user_profile(user, role=role, team=team, is_team_owner=is_team_owner)
    return user
