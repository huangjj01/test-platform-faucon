"""python-consul client that accepts CONSUL_HTTP_ADDR as a URL.

The installed client reads CONSUL_HTTP_ADDR itself and only accepts
``host:port``. DMA keeps the ``http://host:port`` form, so this helper
hides that variable while constructing the client.
"""
import os
from contextlib import contextmanager

from app.config import settings


@contextmanager
def _hide_url_consul_addr():
    key = 'CONSUL_HTTP_ADDR'
    raw = os.environ.get(key)
    if raw and '://' in raw:
        os.environ.pop(key, None)
        try:
            yield
        finally:
            os.environ[key] = raw
        return
    yield


def consul_client():
    import consul

    with _hide_url_consul_addr():
        return consul.Consul(
            host=settings.consul_host,
            port=int(settings.consul_port),
            scheme='http',
            dc=settings.consul_dc or None,
        )
