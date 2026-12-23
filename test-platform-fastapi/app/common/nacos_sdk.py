"""Minimal Nacos Open API client for registry and config."""
from __future__ import annotations

import json
import os
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class NacosError(RuntimeError):
    pass


class NacosClient:
    def __init__(self):
        server = (os.getenv('NACOS_SERVER') or os.getenv('REGISTRY_SERVER') or '').strip()
        if not server:
            raise NacosError('NACOS_SERVER is required')
        if not server.startswith('http'):
            server = 'http://' + server
        self.base = server.rstrip('/')
        self.namespace = (os.getenv('NACOS_NAMESPACE') or os.getenv('REGISTRY_NAMESPACE') or '').strip()
        self.group = (os.getenv('NACOS_GROUP') or os.getenv('REGISTRY_GROUP') or 'DMA_TEST').strip()
        self.username = (os.getenv('NACOS_USERNAME') or os.getenv('REGISTRY_USERNAME') or '').strip()
        self.password = os.getenv('NACOS_PASSWORD') or os.getenv('REGISTRY_PASSWORD') or ''
        self._token = ''
        self._token_expire = 0

    def _login(self):
        if not self.username:
            return ''
        if self._token and time.time() < self._token_expire:
            return self._token
        payload = urlencode({'username': self.username, 'password': self.password}).encode()
        request = Request(
            self.base + '/nacos/v1/auth/login',
            data=payload,
            headers={'Content-Type': 'application/x-www-form-urlencoded'},
            method='POST',
        )
        with urlopen(request, timeout=15) as response:
            body = json.loads(response.read().decode('utf-8'))
        token = body.get('accessToken') or ''
        if not token:
            raise NacosError('Nacos login failed')
        self._token = token
        self._token_expire = time.time() + max(int(body.get('tokenTtl') or 18000) - 60, 60)
        return token

    def request(self, path, params=None, data=None, method='GET'):
        query = dict(params or {})
        token = self._login()
        if token:
            query['accessToken'] = token
        url = self.base + path
        if query:
            url += '?' + urlencode(query)
        body = None
        headers = {}
        if data is not None:
            body = urlencode(data).encode()
            headers['Content-Type'] = 'application/x-www-form-urlencoded'
        request = Request(url, data=body, headers=headers, method=method)
        try:
            with urlopen(request, timeout=15) as response:
                return response.read().decode('utf-8')
        except HTTPError as exc:
            detail = exc.read().decode('utf-8', 'replace')
            raise NacosError(f'Nacos {method} {path} failed: {exc.code} {detail}') from exc

    def get_config(self, data_id, group=None):
        params = {'dataId': data_id, 'group': group or self.group}
        if self.namespace:
            params['tenant'] = self.namespace
        content = self.request('/nacos/v1/cs/configs', params=params)
        if not content or content == 'config data not exist':
            raise NacosError(f'Nacos config {data_id} is missing')
        return content

    def publish_config(self, data_id, content, group=None):
        payload = {'dataId': data_id, 'group': group or self.group, 'content': content, 'type': 'json'}
        if self.namespace:
            payload['tenant'] = self.namespace
        result = self.request('/nacos/v1/cs/configs', data=payload, method='POST')
        if result.strip() != 'true':
            raise NacosError(f'Nacos publish {data_id} failed: {result}')

    def register(self, name, address, port, healthy=True):
        payload = {
            'serviceName': name,
            'ip': address,
            'port': int(port),
            'groupName': self.group,
            'ephemeral': 'true',
            'healthy': 'true' if healthy else 'false',
            'enabled': 'true',
        }
        if self.namespace:
            payload['namespaceId'] = self.namespace
        self.request('/nacos/v1/ns/instance', data=payload, method='POST')

    def beat(self, name, address, port):
        beat = {
            'serviceName': name,
            'ip': address,
            'port': int(port),
            'groupName': self.group,
            'ephemeral': True,
        }
        params = {
            'serviceName': name,
            'ip': address,
            'port': int(port),
            'groupName': self.group,
            'ephemeral': 'true',
            'beat': json.dumps(beat, separators=(',', ':')),
        }
        if self.namespace:
            params['namespaceId'] = self.namespace
        self.request('/nacos/v1/ns/instance/beat', params=params, method='PUT')

    def deregister(self, name, address, port):
        params = {
            'serviceName': name,
            'ip': address,
            'port': int(port),
            'groupName': self.group,
            'ephemeral': 'true',
        }
        if self.namespace:
            params['namespaceId'] = self.namespace
        self.request('/nacos/v1/ns/instance', params=params, method='DELETE')

    def list_instances(self, name):
        params = {'serviceName': name, 'groupName': self.group, 'healthyOnly': 'true'}
        if self.namespace:
            params['namespaceId'] = self.namespace
        raw = self.request('/nacos/v1/ns/instance/list', params=params)
        try:
            payload = json.loads(raw)
        except ValueError:
            return []
        return payload.get('hosts') or []
