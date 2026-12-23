"""App 启动钩子：进程启动时初始化 Redis 连接，并按需注册到 Consul。

Django 在所有 app 加载完成后调用 ``AppConfig.ready()``，这里是平台唯一的"启动脚本"。
所有初始化都是尽力而为：Redis / Consul 不可用只打 warning，不阻止进程启动。
"""

import atexit
import logging
import os
import sys

from django.apps import AppConfig
from django.conf import settings

logger = logging.getLogger(__name__)


class TestingPlatformConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'app'
    _local_service_id = None

    def ready(self):
        if self._skip_runtime_init():
            return
        self._init_redis()
        if getattr(settings, 'USE_CONSUL', False):
            self._init_consul()
        else:
            logger.info('INFRA_MODE=%s: skip Consul and Vault', getattr(settings, 'INFRA_MODE', 'standalone'))

    def _skip_runtime_init(self):
        """判断当前进程是否应跳过外部依赖初始化。"""
        # 跑单元测试时不连真实的 Redis / Consul。
        if 'test' in sys.argv:
            return True
        # runserver 会在 reloader 父进程和子进程各 load 一次；只在真正提供服务的子进程注册。
        if 'runserver' in sys.argv and os.environ.get('RUN_MAIN') != 'true':
            return True
        return False

    def _init_redis(self):
        """建立全局 Redis 连接（写入 app.common.redis_client.redis_connection）。

        K8s 下直接连（Redis 应当存在）；本地先探测端口，没起 Redis 就跳过，
        此时 RedisClient.exists() 返回 0，而 set/get/delete 会抛 RuntimeError。
        """
        from utils.helper import redis_conn, redis_disconn
        from utils.local_deps import is_redis_available

        if getattr(settings, 'IS_K8S', False) or is_redis_available():
            try:
                redis_conn()
                logger.info('Redis connected')
            except Exception as exc:
                logger.warning('Redis connection failed: %s', exc)
        else:
            logger.warning(
                'Redis not running on %s:%s',
                getattr(settings, 'REDIS_HOST', '127.0.0.1'),
                getattr(settings, 'REDIS_PORT', 6379),
            )
        atexit.register(redis_disconn)

    def _init_consul(self):
        """把平台自身注册为 Consul 服务 ``testing-platform``。

        - K8s：以 Pod IP 注册，带 TCP 健康检查；进程退出时注销。
        - 本地：先写入默认 KV（benchType），再以 HOST:PORT 注册，不做健康检查。
          本地不注册 atexit 注销，重启时同 service_id 会覆盖旧记录。
        """
        from utils.helper import deregister_service, register_service
        from utils.local_deps import is_consul_available, register_local_service, seed_local_consul_kv

        if getattr(settings, 'IS_K8S', False):
            ip = os.environ['POD_IP']
            port = int(os.environ['SERVER_PORT'])
            service_id = f'testing-platform-{ip}'
            if getattr(settings, 'ENABLE_CONSUL_REGISTER', True):
                register_service('testing-platform', service_id, ip, port)
                atexit.register(deregister_service, service_id)
            return

        if not is_consul_available():
            logger.warning(
                'Consul not running on %s:%s',
                getattr(settings, 'CONSUL_HOST', '127.0.0.1'),
                getattr(settings, 'CONSUL_PORT', 8500),
            )
            return

        try:
            seed_local_consul_kv()
            if getattr(settings, 'ENABLE_CONSUL_REGISTER', True):
                host = getattr(settings, 'HOST', '127.0.0.1')
                port = int(getattr(settings, 'PORT', 8000))
                # service_id 与 consul_views._platform_defaults 保持一致，前端可据此手动注销。
                self._local_service_id = f'testing-platform-local-{host}-{port}'
                register_local_service(
                    'testing-platform', self._local_service_id, host, port,
                )
        except Exception as exc:
            logger.warning('Local consul setup failed: %s', exc)
