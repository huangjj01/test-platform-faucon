import json
import os
from unittest.mock import patch

os.environ.setdefault('RUN_ENV', 'local')

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings


@override_settings(ENABLE_SCHEDULERS=False, ENABLE_CONSUL_REGISTER=False)
class ConsulViewAuthTests(TestCase):
    def setUp(self):
        self.client = Client()

    def test_status_requires_login(self):
        response = self.client.get('/api/consul/status')
        self.assertEqual(response.status_code, 401)


@override_settings(ENABLE_SCHEDULERS=False, ENABLE_CONSUL_REGISTER=False, HOST='127.0.0.1', PORT=8000)
class ConsulViewTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user('consul-user', password='test-pass-123')
        self.client.login(username='consul-user', password='test-pass-123')

    @patch('app.views.consul_views.is_consul_available', return_value=False)
    def test_status_when_unavailable(self, _available):
        response = self.client.get('/api/consul/status')
        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content)
        self.assertEqual(payload['code'], 200)
        self.assertFalse(payload['data']['available'])
        self.assertEqual(payload['data']['services'], [])

    @patch('app.views.consul_views._list_agent_services', return_value=[
        {'id': 'svc-1', 'name': 'testing-platform', 'address': '127.0.0.1', 'port': 8000, 'tags': []},
    ])
    @patch('app.views.consul_views.is_consul_available', return_value=True)
    def test_status_lists_services(self, _available, _list):
        response = self.client.get('/api/consul/status')
        payload = json.loads(response.content)
        self.assertEqual(len(payload['data']['services']), 1)
        self.assertEqual(payload['data']['defaults']['service_name'], 'testing-platform')

    @patch('app.views.consul_views.is_consul_available', return_value=False)
    def test_register_requires_consul(self, _available):
        response = self.client.post(
            '/api/consul/register',
            data=json.dumps({}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)

    @patch('app.views.consul_views.register_service')
    @patch('app.views.consul_views.is_consul_available', return_value=True)
    def test_register_success(self, _available, register_service):
        response = self.client.post(
            '/api/consul/register',
            data=json.dumps({
                'service_name': 'testing-platform',
                'address': '127.0.0.1',
                'port': 8000,
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content)
        self.assertEqual(payload['code'], 200)
        register_service.assert_called_once()
        kwargs = register_service.call_args.kwargs
        self.assertTrue(kwargs['force'])

    @patch('app.views.consul_views.deregister_service')
    @patch('app.views.consul_views.is_consul_available', return_value=True)
    def test_deregister_success(self, _available, deregister_service):
        response = self.client.post(
            '/api/consul/deregister',
            data=json.dumps({'service_id': 'svc-1'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        deregister_service.assert_called_once_with('svc-1', force=True)
