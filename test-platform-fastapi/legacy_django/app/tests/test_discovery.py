import os
from unittest.mock import patch

os.environ.setdefault('RUN_ENV', 'local')

from django.test import TestCase, override_settings

from app.common.consul_client import DEFAULT_BENCH_TYPES, get_bench_types
from app.common.discovery import list_benchmark_hosts
from app.models import BenchmarkWorker


@override_settings(ENABLE_SCHEDULERS=False, ENABLE_CONSUL_REGISTER=False, USE_CONSUL=False)
class StandaloneDiscoveryTests(TestCase):
    def test_hosts_come_from_env_and_workers(self):
        BenchmarkWorker.objects.create(
            run_id='run-a',
            bench_type='http',
            container_id='cid-a',
            container_name='bench-http-a',
            host='10.0.0.8',
            port=8112,
            status='running',
        )
        with patch.dict(os.environ, {'BENCH_HTTP_HOSTS': '127.0.0.1,10.0.0.8'}):
            hosts = list_benchmark_hosts('http')
        self.assertEqual(hosts, ['127.0.0.1', '10.0.0.8'])

    def test_does_not_query_consul(self):
        with patch('app.common.discovery._hosts_from_consul') as consul_hosts:
            hosts = list_benchmark_hosts('kafka')
        consul_hosts.assert_not_called()
        self.assertEqual(hosts, [])

    def test_bench_types_use_defaults(self):
        self.assertEqual(get_bench_types(), DEFAULT_BENCH_TYPES)


@override_settings(ENABLE_SCHEDULERS=False, ENABLE_CONSUL_REGISTER=False, USE_CONSUL=True)
class ConsulDiscoveryTests(TestCase):
    @patch('app.common.discovery._hosts_from_consul', return_value=['10.1.2.3'])
    def test_merges_consul_hosts(self, _consul_hosts):
        with patch.dict(os.environ, {'BENCH_HTTP_HOSTS': '127.0.0.1'}):
            hosts = list_benchmark_hosts('http')
        self.assertEqual(hosts, ['127.0.0.1', '10.1.2.3'])
