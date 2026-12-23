"""Redis 的薄封装。连接本身由 apps.py 启动时赋给模块级 redis_connection。

没连上时 exists 返回 0（调用方当成「锁不存在」继续），
set / get / delete 则抛 RuntimeError。所以 Redis 挂了不会挡住执行，只是失去互斥。
"""

import json
import logging

logger = logging.getLogger(__name__)

try:
    from app.native_redis import redis_connection
except Exception:
    redis_connection = None


class RedisClient:
    def _client(self):
        if redis_connection is None:
            raise RuntimeError('Redis is not available in the current environment.')
        return redis_connection

    def set(self, name, value, ex=None):
        return self._client().set(name, value, ex=ex)

    def get(self, name):
        return self._client().get(name)

    def delete(self, name):
        return self._client().delete(name)

    def exists(self, name):
        if redis_connection is None:
            return 0
        return self._client().exists(name)

    def hgetall(self, name):
        return json.dumps(self._client().hgetall(name))

    def hset(self, name, field, value):
        return self._client().hset(name=name, key=field, value=value)
