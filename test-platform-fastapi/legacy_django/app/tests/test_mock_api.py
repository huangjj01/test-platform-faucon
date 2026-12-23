import json
import os

os.environ.setdefault('RUN_ENV', 'local')

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings

from app.models import MockApiInfo
from app.views.mock_views import get_data


@override_settings(ENABLE_SCHEDULERS=False, ENABLE_CONSUL_REGISTER=False)
class MockApiTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user('tester', password='pass-123')
        self.client.login(username='tester', password='pass-123')

    def test_add_and_serve_mock(self):
        response = self.client.post(
            '/api/mock/mockApiInfo/add',
            data=json.dumps({
                'path': '/demo/ping',
                'status': 200,
                'delay': 0,
                'response': {'ok': True},
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        get_data.cache_clear()

        public = self.client.get('/demo/ping')
        self.assertEqual(public.status_code, 200)
        self.assertEqual(json.loads(public.content), {'ok': True})

    def test_serve_mock_logs_request_details(self):
        MockApiInfo.objects.create(
            path='/demo/echo',
            response='{"ok": true}',
            status=200,
        )
        get_data.cache_clear()
        with self.assertLogs('app.views.mock_views', level='INFO') as captured:
            response = self.client.post(
                '/demo/echo?trace=1',
                data=json.dumps({'user': 'demo'}),
                content_type='application/json',
                HTTP_X_TRACE='abc',
            )
        self.assertEqual(response.status_code, 200)
        joined = '\n'.join(captured.output)
        self.assertIn('mock POST /demo/echo', joined)
        self.assertIn('found=True', joined)
        self.assertIn("'trace': '1'", joined)
        self.assertIn('X-Trace', joined)
        self.assertIn('{"user": "demo"}', joined)

    def test_missing_mock_returns_404(self):
        response = self.client.get('/not-configured')
        self.assertEqual(response.status_code, 404)

    def test_delete_mock(self):
        MockApiInfo.objects.create(path='/gone', response='{"a":1}', status=200)
        response = self.client.post(
            '/api/mock/mockApiInfo/del',
            data=json.dumps({'path': '/gone'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(MockApiInfo.objects.filter(path='/gone').exists())
