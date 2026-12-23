"""运行环境探测：决定"跑在哪"(RUN_ENV) 和"依赖哪些基础设施"(INFRA_MODE)。

本模块在 settings.py / manage.py / vault_client.py 之前被导入，只依赖 os，
不能 import Django 任何东西（此时 settings 还没加载）。

两个正交维度：

    RUN_ENV     local | k8s           影响 DB 选型（SQLite / MySQL）、DEBUG 默认值、监听地址
    INFRA_MODE  consul | standalone   影响是否连 Consul 做服务发现、是否从 Vault 读密钥

派生出的布尔常量（IS_LOCAL / IS_K8S / USE_CONSUL / USE_VAULT）会被 settings.py
原样转存到应用配置，业务代码统一通过 settings.XXX 读取。
"""

import os

# 本地开发时各依赖的默认地址；K8s 下这些值必须由环境变量注入。
LOCAL_DEFAULTS = {
    'HOST': '127.0.0.1',
    'PORT': '8000',
    'CONSUL_HOST': '127.0.0.1',
    'CONSUL_PORT': '8500',
    'REDIS_HOST': '127.0.0.1',
    'REDIS_PORT': '6379',
}


def detect_run_env():
    """判定运行环境。

    优先级：
    1. RUN_ENV=k8s 显式指定
    2. K8s 注入变量（KUBERNETES_SERVICE_HOST / POD_IP）→ 自动 k8s
    3. RUN_ENV=local 显式指定
    4. 默认 local（开发者笔记本）

    注意：不要在 manage.py 里 setdefault('RUN_ENV','local')，否则 Pod 内也会误判为 local。
    """
    explicit = os.environ.get('RUN_ENV', '').strip().lower()
    if explicit == 'k8s':
        return 'k8s'
    if os.environ.get('KUBERNETES_SERVICE_HOST') or os.environ.get('POD_IP'):
        return 'k8s'
    if explicit == 'local':
        return 'local'
    return 'local'


def detect_infra_mode(run_env):
    """基础设施依赖模式。

    INFRA_MODE=standalone  不连 Consul / Vault，密钥和压测机都走环境变量
    INFRA_MODE=consul      服务发现走 Consul，密钥走 Vault

    未显式指定时默认 consul（本地也会注册）。不想依赖时设 INFRA_MODE=standalone。
    ``run_env`` 目前未参与判断，保留参数是为了以后按环境区分默认值。
    """
    explicit = os.environ.get('INFRA_MODE', '').strip().lower()
    if explicit in ('standalone', 'consul'):
        return explicit
    return 'consul'


# 模块导入时即计算一次，整个进程生命周期内不变。
RUN_ENV = detect_run_env()
IS_LOCAL = RUN_ENV == 'local'
IS_K8S = RUN_ENV == 'k8s'
INFRA_MODE = detect_infra_mode(RUN_ENV)
# Consul 与 Vault 目前绑定在同一个开关上：要么都用，要么都不用。
USE_CONSUL = INFRA_MODE == 'consul'
USE_VAULT = INFRA_MODE == 'consul'


def get_env(key, default=None, required_in_k8s=False):
    """读取环境变量。

    ``required_in_k8s=True`` 时，若运行在 K8s 且变量为空则直接抛错，
    让 Pod 启动即失败（fail fast），而不是带着错误配置跑起来。
    本地环境下该参数不生效，返回 ``default``。
    """
    value = os.environ.get(key, default)
    if IS_K8S and required_in_k8s and not value:
        raise RuntimeError(f'Missing required env var: {key}')
    return value
