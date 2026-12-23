"""Kubernetes benchmark Job manifest and executor contract tests."""
from __future__ import annotations

import os
import unittest
from unittest.mock import Mock, patch

from app.benchmark.kubernetes_jobs import build_job_manifest, job_name
from app.benchmark.engines.wrk2 import build_job_env


class KubernetesJobManifestTests(unittest.TestCase):
    def test_post_job_env_contains_body_for_lua_generation(self):
        env = build_job_env({
            'urls': 'http://api.test/submit',
            'http_type': 'POST',
            'headers': '{"Content-Type":"application/json"}',
            'msg': '{"source":"test"}',
        })
        self.assertEqual(env['HTTP_METHOD'], 'POST')
        self.assertEqual(env['BODY'], '{"source":"test"}')
        self.assertEqual(env['HEADERS'], 'Content-Type: application/json')

    def test_manifest_contains_wrk2_environment_and_cleanup_policy(self):
        manifest = build_job_manifest(
            run_id='abc123',
            image='registry.example/bench-http:20261223',
            namespace='test-platform',
            env={'TARGET_URL': 'http://api.test/health', 'DURATION': '1s'},
            ttl_seconds=300,
            active_deadline_seconds=90,
        )
        self.assertEqual(manifest['apiVersion'], 'batch/v1')
        self.assertEqual(manifest['kind'], 'Job')
        self.assertEqual(manifest['metadata']['name'], job_name('abc123'))
        self.assertEqual(manifest['metadata']['namespace'], 'test-platform')
        self.assertEqual(manifest['spec']['ttlSecondsAfterFinished'], 300)
        self.assertEqual(manifest['spec']['activeDeadlineSeconds'], 90)
        pod = manifest['spec']['template']['spec']
        self.assertEqual(pod['restartPolicy'], 'Never')
        container = pod['containers'][0]
        self.assertEqual(container['image'], 'registry.example/bench-http:20261223')
        self.assertEqual({item['name']: item['value'] for item in container['env']}, {
            'TARGET_URL': 'http://api.test/health',
            'DURATION': '1s',
        })
        self.assertEqual(container['resources'], {
            'requests': {'cpu': '100m', 'memory': '128Mi'},
            'limits': {'cpu': '1', 'memory': '512Mi'},
        })

    def test_manifest_uses_custom_job_resources(self):
        manifest = build_job_manifest(
            run_id='custom-resources', image='image', namespace='ns', env={},
            ttl_seconds=10, active_deadline_seconds=20,
            resources={
                'cpu_request': '250m', 'cpu_limit': '2',
                'memory_request': '256Mi', 'memory_limit': '1Gi',
            },
        )
        self.assertEqual(manifest['spec']['template']['spec']['containers'][0]['resources'], {
            'requests': {'cpu': '250m', 'memory': '256Mi'},
            'limits': {'cpu': '2', 'memory': '1Gi'},
        })

    def test_manifest_rejects_invalid_job_resource_quantity(self):
        with self.assertRaises(ValueError):
            build_job_manifest(
                run_id='bad-resources', image='image', namespace='ns', env={},
                ttl_seconds=10, active_deadline_seconds=20,
                resources={'cpu_limit': 'unlimited'},
            )

    def test_service_account_is_optional(self):
        without = build_job_manifest('run-1', 'image', 'ns', {}, 10, 20)
        self.assertNotIn('serviceAccountName', without['spec']['template']['spec'])
        with_account = build_job_manifest(
            'run-2', 'image', 'ns', {}, 10, 20, service_account='benchmark-runner'
        )
        self.assertEqual(
            with_account['spec']['template']['spec']['serviceAccountName'],
            'benchmark-runner',
        )


class KubernetesJobClientTests(unittest.TestCase):
    def test_auto_selects_kubernetes_inside_cluster(self):
        from app.benchmark import job_runner

        with patch.object(job_runner.settings, 'run_env', 'k8s'), \
                patch.object(job_runner.service_endpoints, 'BENCH_EXECUTOR', 'auto'):
            self.assertEqual(job_runner._executor_mode(), 'kubernetes')

    def test_explicit_docker_remains_available_for_local_runs(self):
        from app.benchmark import job_runner

        with patch.object(job_runner.settings, 'run_env', 'k8s'), \
                patch.object(job_runner.service_endpoints, 'BENCH_EXECUTOR', 'docker'):
            self.assertEqual(job_runner._executor_mode(), 'docker')

    def test_create_uses_batch_api(self):
        from app.benchmark.kubernetes_jobs import KubernetesJobClient

        batch = Mock()
        client = KubernetesJobClient(batch_api=batch, core_api=Mock(), namespace='ns')
        client.create('run-1', image='image', env={'DURATION': '1s'}, timeout=20)
        batch.create_namespaced_job.assert_called_once()
        kwargs = batch.create_namespaced_job.call_args.kwargs
        self.assertEqual(kwargs['namespace'], 'ns')
        self.assertEqual(kwargs['body']['kind'], 'Job')

    def test_delete_uses_batch_api(self):
        from app.benchmark.kubernetes_jobs import KubernetesJobClient

        batch = Mock()
        client = KubernetesJobClient(batch_api=batch, core_api=Mock(), namespace='ns')
        client.delete('run-1')
        batch.delete_namespaced_job.assert_called_once()
        self.assertEqual(batch.delete_namespaced_job.call_args.kwargs['namespace'], 'ns')


if __name__ == '__main__':
    unittest.main()
