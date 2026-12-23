"""Consul client and platform registration identity."""
from __future__ import annotations

import os
import unittest
from unittest.mock import Mock, patch


class ConsulRegistrationTests(unittest.TestCase):
    def tearDown(self):
        for key in ('CONSUL_HTTP_ADDR', 'POD_IP', 'POD_NAME', 'SERVER_PORT'):
            os.environ.pop(key, None)

    def test_client_accepts_url_consul_addr(self):
        os.environ['CONSUL_HTTP_ADDR'] = 'http://consul.example:8500'
        seen = {}

        def fake_consul(**kwargs):
            seen['env'] = os.environ.get('CONSUL_HTTP_ADDR')
            seen['kwargs'] = kwargs
            return Mock()

        with patch('consul.Consul', side_effect=fake_consul):
            from app.common.consul_sdk import consul_client
            consul_client()

        self.assertIsNone(seen['env'])
        self.assertEqual(os.environ['CONSUL_HTTP_ADDR'], 'http://consul.example:8500')
        self.assertEqual(seen['kwargs']['scheme'], 'http')

    def test_instance_uses_pod_identity(self):
        os.environ['POD_IP'] = '10.1.1.9'
        os.environ['POD_NAME'] = 'test-platform-fastapi-abc'
        os.environ['SERVER_PORT'] = '8000'
        from app.registry_native import instance_identity
        name, instance, address, port = instance_identity()
        self.assertEqual(name, 'testing-platform')
        self.assertEqual(instance, 'testing-platform-test-platform-fastapi-abc')
        self.assertEqual(address, '10.1.1.9')
        self.assertEqual(port, 8000)


if __name__ == '__main__':
    unittest.main()
