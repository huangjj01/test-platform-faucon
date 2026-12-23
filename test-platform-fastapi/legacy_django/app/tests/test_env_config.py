import os
import importlib

from django.test import SimpleTestCase


class EnvConfigTests(SimpleTestCase):
    def test_default_run_env_is_local_without_k8s_signals(self):
        env = {
            'RUN_ENV': 'local',
            'INFRA_MODE': '',
            'POD_IP': '',
            'KUBERNETES_SERVICE_HOST': '',
        }
        with self.subTest('explicit local'):
            with self._reload_env_config(env):
                from platform_config import env_config
                self.assertEqual(env_config.RUN_ENV, 'local')
                self.assertTrue(env_config.IS_LOCAL)
                self.assertEqual(env_config.INFRA_MODE, 'consul')
                self.assertTrue(env_config.USE_CONSUL)
                self.assertTrue(env_config.USE_VAULT)

    def test_pod_ip_implies_k8s(self):
        env = {
            'RUN_ENV': '',
            'POD_IP': '10.0.0.1',
            'INFRA_MODE': '',
        }
        with self._reload_env_config(env):
            from platform_config import env_config
            self.assertEqual(env_config.RUN_ENV, 'k8s')
            self.assertTrue(env_config.IS_K8S)
            self.assertEqual(env_config.INFRA_MODE, 'consul')
            self.assertTrue(env_config.USE_CONSUL)
            self.assertTrue(env_config.USE_VAULT)

    def test_explicit_consul_mode_on_local(self):
        env = {
            'RUN_ENV': 'local',
            'INFRA_MODE': 'consul',
            'POD_IP': '',
            'KUBERNETES_SERVICE_HOST': '',
        }
        with self._reload_env_config(env):
            from platform_config import env_config
            self.assertEqual(env_config.INFRA_MODE, 'consul')
            self.assertTrue(env_config.USE_CONSUL)
            self.assertTrue(env_config.USE_VAULT)

    def test_explicit_standalone_mode_on_k8s(self):
        env = {
            'RUN_ENV': 'k8s',
            'INFRA_MODE': 'standalone',
        }
        with self._reload_env_config(env):
            from platform_config import env_config
            self.assertEqual(env_config.RUN_ENV, 'k8s')
            self.assertEqual(env_config.INFRA_MODE, 'standalone')
            self.assertFalse(env_config.USE_CONSUL)
            self.assertFalse(env_config.USE_VAULT)

    def test_k8s_signals_override_stale_run_env_local(self):
        """模拟 manage.py 误设 RUN_ENV=local 时，Pod 内仍应判定为 k8s。"""
        env = {
            'RUN_ENV': 'local',
            'POD_IP': '10.0.0.1',
            'KUBERNETES_SERVICE_HOST': '10.96.0.1',
            'INFRA_MODE': '',
        }
        with self._reload_env_config(env):
            from platform_config import env_config
            self.assertEqual(env_config.RUN_ENV, 'k8s')
            self.assertTrue(env_config.IS_K8S)

    def _reload_env_config(self, env):
        return _EnvOverride(env)


class _EnvOverride:
    def __init__(self, env):
        self.env = env
        self.backup = {}

    def __enter__(self):
        for key, value in self.env.items():
            self.backup[key] = os.environ.get(key)
            if value == '':
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        import platform_config.env_config as env_config
        importlib.reload(env_config)
        return self

    def __exit__(self, exc_type, exc, tb):
        for key, value in self.backup.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        import platform_config.env_config as env_config
        importlib.reload(env_config)
