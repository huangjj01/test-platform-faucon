"""Consul / Nacos / none registry adapter."""
import json
import logging
import os
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from threading import Event, Thread

from app.common.consul_sdk import consul_client
from app.common.nacos_sdk import NacosClient
from app.config import settings

logger = logging.getLogger(__name__)
SERVICE_NAME = 'testing-platform'
_registered_id = None


class NoopRegistry:
    def register(self, name, instance, address, port, health=False):
        return None

    def deregister(self, instance):
        return None

    def discover(self, name):
        return []


class ConsulRegistry:
    def _client(self):
        return consul_client()

    def register(self, name, instance, address, port, health=False):
        import consul

        kwargs = {
            'name': name,
            'service_id': instance,
            'address': address,
            'port': int(port),
            'tags': ['version=1.0', 'app=testing-platform'],
        }
        if health:
            kwargs['check'] = consul.Check().http(
                f'http://{address}:{int(port)}/health',
                '10s',
                timeout='3s',
            )
        self._client().agent.service.register(**kwargs)

    def deregister(self, instance):
        self._client().agent.service.deregister(instance)

    def discover(self, name):
        _, nodes = self._client().health.service(name, passing=True)
        hosts = []
        for node in nodes or []:
            service = node.get('Service') or {}
            address = service.get('Address') or (node.get('Node') or {}).get('Address')
            if address:
                hosts.append(address)
        return hosts


class NacosRegistry:
    def __init__(self):
        self._client = NacosClient()
        self._stop = Event()
        self._thread = None
        self._target = None

    def register(self, name, instance, address, port, health=False):
        self._client.register(name, address, port, healthy=True)
        self._target = (name, address, int(port))
        if self._thread is None:
            self._thread = Thread(target=self._beat_loop, daemon=True)
            self._thread.start()

    def _beat_loop(self):
        while not self._stop.wait(5):
            if not self._target:
                continue
            name, address, port = self._target
            try:
                self._client.beat(name, address, port)
            except Exception as exc:
                logger.warning('Nacos heartbeat failed: %s', exc)
                try:
                    self._client.register(name, address, port, healthy=True)
                except Exception as retry_exc:
                    logger.warning('Nacos re-register failed: %s', retry_exc)

    def deregister(self, instance):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
        if self._target:
            name, address, port = self._target
            self._client.deregister(name, address, port)
            self._target = None

    def discover(self, name):
        return [item.get('ip') for item in self._client.list_instances(name) if item.get('ip')]


_REGISTRY = None


def get_registry():
    global _REGISTRY
    if _REGISTRY is not None:
        return _REGISTRY
    mode = (settings.service_registry or 'none').lower()
    if mode == 'consul':
        _REGISTRY = ConsulRegistry()
    elif mode == 'nacos':
        _REGISTRY = NacosRegistry()
    else:
        _REGISTRY = NoopRegistry()
    return _REGISTRY


def instance_identity():
    address = (os.getenv('POD_IP') or settings.host or '127.0.0.1').strip()
    port = int(os.getenv('SERVER_PORT') or settings.port)
    pod = (os.getenv('POD_NAME') or '').strip()
    if pod:
        instance = f'{SERVICE_NAME}-{pod}'
    else:
        instance = f'{SERVICE_NAME}-local-{address}-{port}'
    return SERVICE_NAME, instance, address, port


def register_self():
    global _registered_id
    registry = get_registry()
    if isinstance(registry, NoopRegistry):
        return
    name, instance, address, port = instance_identity()
    last_error = None
    for _ in range(5):
        try:
            registry.register(name, instance, address, port, health=bool(os.getenv('POD_IP')))
            _registered_id = instance
            logger.info('Registered %s at %s:%s', instance, address, port)
            return
        except Exception as exc:
            last_error = exc
            logger.warning('Service registry retry: %s', exc)
            time.sleep(2)
    raise RuntimeError(f'Service registry failed: {last_error}')


def deregister_self():
    global _registered_id
    instance = _registered_id
    if not instance:
        return
    try:
        get_registry().deregister(instance)
        logger.info('Deregistered %s', instance)
    except Exception as exc:
        logger.warning('Service deregister skipped: %s', exc)
    finally:
        _registered_id = None
