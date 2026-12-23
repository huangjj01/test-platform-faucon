"""Consul and Nacos config-center selection."""
from __future__ import annotations

import hmac
import json
import os
import unittest
from unittest.mock import patch


class RegistryModeTests(unittest.TestCase):
    def tearDown(self):
        for key in ('CONFIG_CENTER', 'DMA_CONSUL_ROUTE', 'FIX_CONSUL_ROUTE', 'DMA_ROUTE_SIGNING_KEY'):
            os.environ.pop(key, None)

    def test_config_center_prefers_explicit_mode(self):
        os.environ['CONFIG_CENTER'] = 'nacos'
        os.environ['DMA_CONSUL_ROUTE'] = '1'
        from app.dma.kafka_config import config_center
        self.assertEqual(config_center(), 'nacos')

    def test_legacy_consul_route_flag(self):
        os.environ.pop('CONFIG_CENTER', None)
        os.environ['DMA_CONSUL_ROUTE'] = '1'
        from app.dma.kafka_config import config_center
        self.assertEqual(config_center(), 'consul')

    def test_nacos_route_verifies_shared_signature(self):
        os.environ['CONFIG_CENTER'] = 'nacos'
        os.environ['DMA_ROUTE_SIGNING_KEY'] = 'secret'
        payload = '"fixin"'
        signature = hmac.digest(b'secret', b'dma/kafka/active\n' + payload.encode(), 'sha256').hex()
        envelope = json.dumps({'payload': payload, 'signature': signature})
        with patch('app.common.nacos_sdk.NacosClient') as client_cls:
            client_cls.return_value.get_config.return_value = envelope
            from app.dma.kafka_config import read_kv
            self.assertEqual(read_kv('dma/kafka/active'), 'fixin')


if __name__ == '__main__':
    unittest.main()
