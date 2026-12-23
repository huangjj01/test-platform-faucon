import os
from unittest.mock import MagicMock, patch

os.environ.setdefault('RUN_ENV', 'local')

from django.test import TestCase, override_settings

from app.benchmark import docker_scale
from app.models import BenchmarkWorker


@override_settings(ENABLE_SCHEDULERS=False, ENABLE_CONSUL_REGISTER=False)
class DockerScaleTests(TestCase):
    @patch('app.benchmark.docker_scale.is_consul_available', return_value=False)
    @patch('app.benchmark.docker_scale._docker_client')
    @patch('app.benchmark.docker_scale.service_endpoints')
    def test_scale_creates_workers(self, endpoints, docker_client, _consul):
        endpoints.BENCH_HTTP_IMAGE = 'bench-http:local'
        endpoints.BENCH_HTTP_PORT = 8112
        endpoints.BENCH_HTTP_SERVICE = 'benchamark-service'
        endpoints.BENCH_DOCKER_NETWORK = ''
        endpoints.BENCH_DOCKER_HOST_IP = '127.0.0.1'

        container = MagicMock()
        container.id = 'abc123def456'
        container.attrs = {'NetworkSettings': {'Ports': {'8112/tcp': [{'HostPort': '18001'}]}}}
        docker_client.return_value.containers.run.return_value = container

        run_id, workers = docker_scale.scale('http', 1, run_id='run123456')
        self.assertEqual(run_id, 'run123456')
        self.assertEqual(len(workers), 1)
        self.assertEqual(workers[0].port, 18001)
        self.assertEqual(BenchmarkWorker.objects.count(), 1)

    @patch('app.benchmark.docker_scale._docker_client')
    def test_cleanup_stops_workers(self, docker_client):
        worker = BenchmarkWorker.objects.create(
            run_id='run-clean',
            bench_type='http',
            container_id='cid1',
            container_name='bench-http-1',
            host='127.0.0.1',
            port=8112,
            status='running',
        )
        docker_scale.cleanup(run_id='run-clean')
        worker.refresh_from_db()
        self.assertEqual(worker.status, 'stopped')
        docker_client.return_value.containers.get.assert_called()
