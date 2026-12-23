"""Kafka Kubernetes Job input and result contract tests."""
from __future__ import annotations

import unittest

from app.benchmark.kafka_job import build_kafka_job_env, parse_kafka_result
from app.benchmark.kubernetes_jobs import build_job_manifest


class KafkaJobInputTests(unittest.TestCase):
    def test_build_env_maps_existing_benchmark_fields(self):
        env = build_kafka_job_env({
            'topic': 'orders',
            'key': 'account-1',
            'msg': '{"id":"{{UUID}}"}',
            'headers': '{"x-test":"yes"}',
            'count': '20',
            'delay': '5',
            'thread_ops': '3',
        }, brokers='kafka.dma-test.svc:9092')
        self.assertEqual(env['KAFKA_BROKERS'], 'kafka.dma-test.svc:9092')
        self.assertEqual(env['KAFKA_TOPIC'], 'orders')
        self.assertEqual(env['KAFKA_COUNT'], '20')
        self.assertEqual(env['KAFKA_THREADS'], '3')
        self.assertEqual(env['KAFKA_DELAY_MS'], '5')
        self.assertEqual(env['KAFKA_HEADERS_JSON'], '{"x-test": "yes"}')

    def test_missing_brokers_is_rejected(self):
        with self.assertRaises(ValueError):
            build_kafka_job_env({'topic': 'orders', 'msg': '{}'}, brokers='')


class KafkaJobResultTests(unittest.TestCase):
    def test_parse_success_result(self):
        result = parse_kafka_result('{"sent": 20, "failed": 0}')
        self.assertEqual(result['status'], 'finished')
        self.assertEqual(result['sent'], 20)

    def test_parse_invalid_result_is_failed(self):
        result = parse_kafka_result('not-json')
        self.assertEqual(result['status'], 'failed')

    def test_kafka_manifest_uses_kafka_container(self):
        manifest = build_job_manifest(
            'run-1', 'bench-kafka:local', 'test-platform', {'KAFKA_COUNT': '1'},
            300, 60, bench_type='kafka',
        )
        self.assertEqual(manifest['metadata']['labels']['test-platform/bench-type'], 'kafka')
        self.assertEqual(manifest['spec']['template']['spec']['containers'][0]['name'], 'kafka')


if __name__ == '__main__':
    unittest.main()
