import json
import os
from unittest.mock import MagicMock, patch

os.environ.setdefault('RUN_ENV', 'local')

from django.contrib.auth.models import User
from django.test import Client, SimpleTestCase, TestCase, override_settings

from app.benchmark.engines.wrk2 import build_job_env, parse_wrk2_output
from app.benchmark import job_runner
from app.models import BenchmarkTesting, BenchmarkWorker


SAMPLE_WRK2 = """
Running 30s test @ http://example.com/api
  4 threads and 100 connections
  Thread Stats   Avg      Stdev     Max   +/- Stdev
    Latency    12.30ms    4.20ms  80.10ms   89.00%
    Req/Sec     12.50      1.10    14.00    80.00%
  Latency Distribution (HdrHistogram - Recorded Latency)
 50.000%   10.10ms
 75.000%   15.00ms
 90.000%   22.00ms
 99.000%   40.00ms
  1500 requests in 30.00s, 1.20MB read
  Socket errors: connect 0, read 0, write 0, timeout 2
Requests/sec:     49.80
Transfer/sec:     40.96KB
"""


class ImmediateThread:
    def __init__(self, target=None, args=(), kwargs=None, daemon=None):
        self.target = target
        self.args = args
        self.kwargs = kwargs or {}

    def start(self):
        self.target(*self.args, **self.kwargs)


class Wrk2ParseTests(SimpleTestCase):
    def test_parse_metrics(self):
        metrics, parsed = parse_wrk2_output(SAMPLE_WRK2)
        self.assertTrue(parsed)
        self.assertEqual(metrics['requests'], 1500)
        self.assertEqual(metrics['duration_sec'], 30.0)
        self.assertEqual(metrics['rps'], 49.8)
        self.assertEqual(metrics['latency']['avg_ms'], 12.3)
        self.assertEqual(metrics['latency']['p50_ms'], 10.1)
        self.assertEqual(metrics['latency']['p99_ms'], 40.0)
        self.assertEqual(metrics['errors']['timeout'], 2)

    def test_parse_garbage(self):
        metrics, parsed = parse_wrk2_output('not a wrk report')
        self.assertFalse(parsed)
        self.assertIsNone(metrics['rps'])

    def test_build_job_env_rejects_bad_url(self):
        with self.assertRaises(ValueError):
            build_job_env({'urls': 'example.com'})


@override_settings(ENABLE_SCHEDULERS=False, ENABLE_CONSUL_REGISTER=False)
class HttpBenchJobTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user('bench', password='pass-123')
        self.client.login(username='bench', password='pass-123')
        self.case = BenchmarkTesting.objects.create(
            name='http-order',
            bench_type='http',
            urls='http://example.com/api',
            threads='4',
            duration='5s',
            connections='10',
            qps='20',
            http_type='GET',
        )

    def _docker(self, logs=SAMPLE_WRK2, exit_code=0):
        container = MagicMock()
        container.id = 'cid-http-1'
        container.wait.return_value = {'StatusCode': exit_code}
        container.logs.return_value = logs.encode('utf-8')
        client = MagicMock()
        client.ping.return_value = True
        client.containers.run.return_value = container
        client.containers.get.return_value = container
        return client, container

    @patch('app.benchmark.docker_scale._docker_client')
    @patch('app.benchmark.job_runner._docker_client')
    @patch('app.benchmark.job_runner.threading.Thread', ImmediateThread)
    def test_exec_writes_result(self, job_docker, scale_docker):
        client, container = self._docker()
        job_docker.return_value = client
        scale_docker.return_value = client

        response = self.client.get('/benchmark/execTesting', {'name': 'http-order'})
        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content)
        self.assertEqual(payload['code'], 200)
        self.assertTrue(payload['data']['run_id'])

        run_kwargs = client.containers.run.call_args.kwargs
        self.assertEqual(run_kwargs['environment']['TARGET_URL'], 'http://example.com/api')
        self.assertEqual(run_kwargs['environment']['QPS'], '20')
        self.assertNotIn('ports', run_kwargs)

        self.case.refresh_from_db()
        self.assertEqual(self.case.status, 'finished')
        result = json.loads(self.case.result)
        self.assertEqual(result['engine'], 'wrk2')
        self.assertEqual(result['metrics']['rps'], 49.8)

        listed = self.client.get('/benchmark/getResult', {'name': 'http-order'})
        body = json.loads(listed.content)
        self.assertEqual(body['result']['metrics']['requests'], 1500)
        container.remove.assert_called()

    def test_exec_requires_url(self):
        self.case.urls = ''
        self.case.save(update_fields=['urls'])
        response = self.client.get('/benchmark/execTesting', {'name': 'http-order'})
        self.assertEqual(response.status_code, 400)
        self.assertIn('urls', json.loads(response.content)['message'])

    @patch('app.benchmark.job_runner._docker_client', side_effect=RuntimeError('no docker'))
    def test_exec_without_docker(self, _docker):
        response = self.client.get('/benchmark/execTesting', {'name': 'http-order'})
        self.assertEqual(response.status_code, 400)
        self.assertIn('Docker', json.loads(response.content)['message'])

    @patch('app.benchmark.docker_scale._docker_client')
    @patch('app.benchmark.job_runner._docker_client')
    @patch('app.benchmark.job_runner.threading.Thread', ImmediateThread)
    def test_exec_builds_missing_image(self, job_docker, scale_docker):
        class ImageNotFound(Exception):
            pass

        client, container = self._docker()
        client.images.get.side_effect = ImageNotFound('missing')
        job_docker.return_value = client
        scale_docker.return_value = client

        response = self.client.get('/benchmark/execTesting', {'name': 'http-order'})
        self.assertEqual(response.status_code, 200)
        client.images.build.assert_called_once()
        build_kwargs = client.images.build.call_args.kwargs
        self.assertTrue(build_kwargs['path'].endswith('bench/http'))
        self.assertEqual(build_kwargs['tag'], 'test-platform/bench-http:local')

    @patch('app.benchmark.docker_scale._docker_client')
    @patch('app.benchmark.job_runner._docker_client')
    def test_stop_kills_container(self, job_docker, scale_docker):
        client = MagicMock()
        job_docker.return_value = client
        scale_docker.return_value = client
        self.case.status = 'running'
        self.case.run_id = 'runstop1'
        self.case.save(update_fields=['status', 'run_id'])
        BenchmarkWorker.objects.create(
            run_id='runstop1',
            bench_type='http',
            container_id='cid-stop',
            container_name='bench-http-stop',
            host='local-docker',
            port=0,
            status='running',
        )

        response = self.client.get('/benchmark/sendStop', {'name': 'http-order'})
        self.assertEqual(response.status_code, 200)
        self.case.refresh_from_db()
        self.assertEqual(self.case.status, 'stopped')
        client.containers.get.assert_called()
        worker = BenchmarkWorker.objects.get(container_id='cid-stop')
        self.assertEqual(worker.status, 'stopped')

    def test_host_list_and_expansion(self):
        hosts = json.loads(self.client.get('/benchmark/getBenchmarkHostList').content)
        self.assertEqual(hosts['list'], ['local-docker'])
        expansion = json.loads(self.client.get('/benchmark/expansion', {
            'bench_type': 'http',
            'replicas': '2',
        }).content)
        self.assertEqual(expansion['code'], 200)
        self.assertEqual(expansion['instances'], ['local-docker'])
        self.assertEqual(expansion['run_id'], '')
