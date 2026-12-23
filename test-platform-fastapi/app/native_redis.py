"""Redis or in-memory lock/session helper for the Django-free runtime."""
import time

from app.config import settings

_memory = {}


class MemoryRedis:
    def set(self, name, value, ex=None):
        expires = time.time() + int(ex) if ex else None
        _memory[name] = (expires, value)
        return True

    def setex(self, name, ttl, value):
        return self.set(name, value, ex=ttl)

    def get(self, name):
        item = _memory.get(name)
        if not item:
            return None
        expires, value = item
        if expires is not None and expires < time.time():
            _memory.pop(name, None)
            return None
        return value

    def delete(self, name):
        return 1 if _memory.pop(name, None) is not None else 0

    def exists(self, name):
        return 1 if self.get(name) is not None else 0

    def expire(self, name, ttl):
        item = _memory.get(name)
        if not item:
            return False
        _memory[name] = (time.time() + int(ttl), item[1])
        return True

    def incr(self, name):
        current = self.get(name)
        value = int(current or 0) + 1
        expires = None
        item = _memory.get(name)
        if item:
            expires = item[0]
        _memory[name] = (expires, str(value))
        return value

    def ping(self):
        return True


def connect():
    url = (settings.redis_url or '').strip()
    if not url or url.startswith('memory:'):
        return MemoryRedis()
    try:
        import redis
        client = redis.Redis.from_url(url, decode_responses=True)
        client.ping()
        return client
    except Exception:
        if settings.run_env == 'local' or settings.infra_mode == 'standalone':
            return MemoryRedis()
        raise


redis_connection = connect()
