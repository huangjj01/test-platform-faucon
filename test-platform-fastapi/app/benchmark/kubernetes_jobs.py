"""Small Kubernetes API client for one-off benchmark Jobs.

The module imports the Kubernetes SDK lazily so local development and the
existing Docker executor do not need a live cluster at import time.
"""
from __future__ import annotations

import os
import re
import time
from typing import Dict, Optional


JOB_PREFIX = 'bench-'
DEFAULT_JOB_RESOURCES = {
    'cpu_request': '100m',
    'cpu_limit': '1',
    'memory_request': '128Mi',
    'memory_limit': '512Mi',
}
_RESOURCE_RE = re.compile(r'^[0-9]+(?:\.[0-9]+)?(?:m|Ki|Mi|Gi|Ti|Pi|Ei)?$')


def normalize_job_resources(resources=None):
    """Return explicit Kubernetes requests and limits for every benchmark Job."""
    values = dict(DEFAULT_JOB_RESOURCES)
    for key in values:
        aliases = (key, 'job_' + key)
        value = next(
            (
                resources.get(alias)
                for alias in aliases
                if resources and resources.get(alias) not in (None, '')
            ),
            None,
        )
        if value is not None:
            values[key] = str(value).strip()
        if not _RESOURCE_RE.match(values[key]):
            raise ValueError('%s must be a valid Kubernetes resource quantity.' % key)
    return values


def job_name(run_id: str, bench_type: str = 'http') -> str:
    """Return a DNS-1123 Job name derived from a benchmark run id."""
    value = re.sub(r'[^a-z0-9-]+', '-', str(run_id).lower()).strip('-') or 'run'
    kind = re.sub(r'[^a-z0-9-]+', '-', str(bench_type).lower()).strip('-') or 'http'
    return (JOB_PREFIX + kind + '-' + value)[:63].rstrip('-')


def build_job_manifest(
    run_id: str,
    image: str,
    namespace: str,
    env: Dict[str, str],
    ttl_seconds: int,
    active_deadline_seconds: int,
    service_account: str = '',
    bench_type: str = 'http',
    resources: Optional[Dict[str, str]] = None,
) -> dict:
    """Build a plain Kubernetes Job manifest for easy testing and logging."""
    name = job_name(run_id, bench_type)
    labels = {
        'app': 'test-platform-benchmark',
        'test-platform/bench-type': str(bench_type),
        'test-platform/run-id': str(run_id),
    }
    container_env = [
        {'name': str(key), 'value': str(value)}
        for key, value in sorted((env or {}).items())
        if value is not None
    ]
    normalized_resources = normalize_job_resources(resources)
    pod_spec = {
        'restartPolicy': 'Never',
        'containers': [{
            'name': str(bench_type),
            'image': image,
            'imagePullPolicy': os.getenv('BENCH_JOB_IMAGE_PULL_POLICY', 'IfNotPresent'),
            'env': container_env,
            'resources': {
                'requests': {
                    'cpu': normalized_resources['cpu_request'],
                    'memory': normalized_resources['memory_request'],
                },
                'limits': {
                    'cpu': normalized_resources['cpu_limit'],
                    'memory': normalized_resources['memory_limit'],
                },
            },
        }],
    }
    if service_account:
        pod_spec['serviceAccountName'] = service_account
    return {
        'apiVersion': 'batch/v1',
        'kind': 'Job',
        'metadata': {'name': name, 'namespace': namespace, 'labels': labels},
        'spec': {
            'backoffLimit': 0,
            'ttlSecondsAfterFinished': int(ttl_seconds),
            'activeDeadlineSeconds': int(active_deadline_seconds),
            'template': {
                'metadata': {'labels': labels},
                'spec': pod_spec,
            },
        },
    }


class KubernetesJobClient:
    """Wrapper around the Kubernetes batch and core APIs used by benchmarks."""

    def __init__(self, batch_api=None, core_api=None, namespace: Optional[str] = None, bench_type='http'):
        self.namespace = namespace or os.getenv('BENCH_K8S_NAMESPACE', 'test-platform')
        self.bench_type = bench_type
        if batch_api is None or core_api is None:
            from kubernetes import client, config
            if os.getenv('KUBERNETES_SERVICE_HOST'):
                config.load_incluster_config()
            else:
                config.load_kube_config(
                    config_file=os.getenv('KUBECONFIG') or None,
                    context=os.getenv('BENCH_K8S_CONTEXT') or None,
                )
            batch_api = batch_api or client.BatchV1Api()
            core_api = core_api or client.CoreV1Api()
        self.batch_api = batch_api
        self.core_api = core_api

    def create(self, run_id, image, env, timeout, bench_type=None, resources=None):
        ttl = int(os.getenv('BENCH_JOB_TTL_SECONDS', '300') or 300)
        service_account = os.getenv('BENCH_JOB_SERVICE_ACCOUNT', '')
        manifest = build_job_manifest(
            run_id=run_id,
            image=image,
            namespace=self.namespace,
            env=env,
            ttl_seconds=ttl,
            active_deadline_seconds=max(int(timeout), 1),
            service_account=service_account,
            bench_type=bench_type or self.bench_type,
            resources=resources,
        )
        return self.batch_api.create_namespaced_job(namespace=self.namespace, body=manifest)

    def status(self, run_id):
        return self.batch_api.read_namespaced_job_status(
            name=job_name(run_id, self.bench_type), namespace=self.namespace,
        )

    def pod_name(self, run_id):
        pods = self.core_api.list_namespaced_pod(
            namespace=self.namespace,
            label_selector='job-name=%s' % job_name(run_id, self.bench_type),
        )
        items = getattr(pods, 'items', None) or []
        return getattr(items[0].metadata, 'name', '') if items else ''

    def logs(self, run_id):
        name = self.pod_name(run_id)
        if not name:
            return ''
        raw = self.core_api.read_namespaced_pod_log(
            name=name, namespace=self.namespace, container=self.bench_type, timestamps=False,
        )
        return raw.decode('utf-8', errors='replace') if isinstance(raw, bytes) else str(raw or '')

    def wait(self, run_id, timeout):
        deadline = time.monotonic() + max(int(timeout), 1)
        last_status = None
        while time.monotonic() < deadline:
            last_status = self.status(run_id)
            status = getattr(last_status, 'status', None)
            if getattr(status, 'succeeded', 0):
                return self.logs(run_id), 0, ''
            if getattr(status, 'failed', 0):
                return self.logs(run_id), 1, 'Kubernetes Job failed'
            time.sleep(min(2, max(deadline - time.monotonic(), 0)))
        return self.logs(run_id), -1, 'Kubernetes Job timed out'

    def delete(self, run_id):
        try:
            from kubernetes.client import V1DeleteOptions
            body = V1DeleteOptions(propagation_policy='Background')
        except ImportError:
            body = {'propagationPolicy': 'Background'}
        return self.batch_api.delete_namespaced_job(
            name=job_name(run_id, self.bench_type), namespace=self.namespace, body=body,
        )
