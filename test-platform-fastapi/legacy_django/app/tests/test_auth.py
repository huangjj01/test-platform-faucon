import json
import os

os.environ.setdefault('RUN_ENV', 'local')

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings


@override_settings(ENABLE_SCHEDULERS=False, ENABLE_CONSUL_REGISTER=False)
class AuthMiddlewareTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.password = 'test-pass-123'
        self.user = User.objects.create_user(
            username='testuser',
            password=self.password,
        )

    def test_protected_api_requires_login(self):
        response = self.client.get('/api/getApiCaseList')
        self.assertEqual(response.status_code, 401)
        payload = json.loads(response.content)
        self.assertEqual(payload['code'], 401)

    def test_login_success(self):
        response = self.client.post(
            '/api/user/login',
            data=json.dumps({'username': 'testuser', 'password': self.password}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content)
        self.assertEqual(payload['code'], 200)
        self.assertEqual(payload['data']['name'], 'testuser')
        self.assertTrue(payload['data']['token'])

    def test_authenticated_api_access(self):
        self.client.login(username='testuser', password=self.password)
        response = self.client.get('/api/user/info')
        self.assertEqual(response.status_code, 200)

    def test_user_info_requires_login(self):
        response = self.client.get('/api/user/info')
        self.assertEqual(response.status_code, 401)

    def test_user_info_returns_real_user(self):
        self.client.login(username='testuser', password=self.password)
        response = self.client.get('/api/user/info')
        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content)
        self.assertEqual(payload['data']['name'], 'testuser')
        self.assertEqual(payload['data']['roles'], ['viewer'])

    def test_admin_role_mapping(self):
        admin = User.objects.create_superuser('adminuser', 'admin@test.com', self.password)
        self.client.login(username=admin.username, password=self.password)
        response = self.client.get('/api/user/info')
        payload = json.loads(response.content)
        self.assertEqual(payload['data']['roles'], ['admin'])

    def test_logout_is_public(self):
        response = self.client.post('/api/user/logout')
        self.assertEqual(response.status_code, 200)

    def test_health_is_public(self):
        response = self.client.get('/health')
        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content)
        self.assertIn(payload.get('infra_mode'), ('standalone', 'consul'))

    def test_mock_public_path_is_public(self):
        response = self.client.get('/some-external-mock-path')
        self.assertNotEqual(response.status_code, 401)
        self.assertEqual(response.status_code, 404)

    def test_mock_admin_requires_login(self):
        response = self.client.get('/api/mock/getMockApiInfo')
        self.assertEqual(response.status_code, 401)

    def test_pfa_mock_is_public(self):
        response = self.client.get('/pfa/demo-path')
        self.assertNotEqual(response.status_code, 401)
        self.assertEqual(response.status_code, 404)

    def test_benchmark_requires_login(self):
        response = self.client.get('/benchmark/getBenchType')
        self.assertEqual(response.status_code, 401)
