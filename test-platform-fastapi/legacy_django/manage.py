"""Django 命令行入口。

除了标准的 execute_from_command_line，这里还根据运行环境改写了 runserver 的默认监听地址：
- K8s：0.0.0.0:$SERVER_PORT（POD_IP、SERVER_PORT 必须注入，否则启动失败）。
- 本地：$HOST:$PORT，默认 127.0.0.1:8000。
这样 ``python manage.py runserver`` 不带参数也能监听到正确地址。
"""

import os
import sys

from django.core.management.commands.runserver import Command as Runserver

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'platform_config.settings')


def main():
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == '__main__':
    from platform_config.env_config import IS_K8S, LOCAL_DEFAULTS, get_env

    if IS_K8S:
        # POD_IP 这里只做存在性校验；apps.py 用它拼 Consul service_id。
        get_env('POD_IP', required_in_k8s=True)
        ip = '0.0.0.0'
        port = int(get_env('SERVER_PORT', required_in_k8s=True))
    else:
        ip = get_env('HOST', LOCAL_DEFAULTS['HOST'])
        port = int(get_env('PORT', LOCAL_DEFAULTS['PORT']))

    Runserver.default_addr = ip
    Runserver.default_port = port
    main()
