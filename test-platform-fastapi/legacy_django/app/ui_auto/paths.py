"""UI 产物目录。不放 MEDIA_ROOT，避免 DEBUG 时被 /media/ 公开。"""

import os

from django.conf import settings


def ui_root():
    return os.path.join(settings.BASE_DIR, 'var', 'ui')


def abs_under_root(relative):
    """把 var/ui 下的相对路径收成绝对路径。越界返回空串。"""
    if not relative:
        return ''
    root = os.path.abspath(ui_root())
    path = os.path.abspath(os.path.join(root, relative))
    if path != root and not path.startswith(root + os.sep):
        return ''
    real_root = os.path.realpath(root)
    real_path = os.path.realpath(path)
    if real_path != real_root and not real_path.startswith(real_root + os.sep):
        return ''
    return real_path


def project_storage_relative(team_id, project_id):
    return os.path.join('projects', str(team_id), str(project_id), 'storage-state.json')


def run_relative(run_id):
    return os.path.join('runs', str(run_id))


def ensure_dir(path):
    os.makedirs(path, mode=0o700, exist_ok=True)
    os.chmod(path, 0o700)


def write_private(path, text):
    ensure_dir(os.path.dirname(path))
    with open(path, 'w', encoding='utf-8') as handle:
        handle.write(text)
    os.chmod(path, 0o600)
