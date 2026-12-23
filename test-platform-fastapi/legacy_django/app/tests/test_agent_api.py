import json
import os
os.environ.setdefault('RUN_ENV', 'local')

from unittest.mock import MagicMock, patch

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings

from app.auth_api_token import create_api_token
from app.models import AutoApiInfo, AutoApiRun, UserProfile
from app.permissions.scopes import (
    SCOPE_CASE_DELETE,
    SCOPE_CASE_EXECUTE,
    SCOPE_CASE_READ,
    SCOPE_CASE_WRITE,
)
from app.tests.auto_api_test_utils import ensure_user_profile, get_or_create_default_team


@override_settings(ENABLE_SCHEDULERS=False, ENABLE_CONSUL_REGISTER=False)
class AgentApiTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.team = get_or_create_default_team()
        self.admin = User.objects.create_user('admin-agent', password='pass-123', is_staff=True, is_superuser=True)
        ensure_user_profile(self.admin, role=UserProfile.ROLE_TESTER, team=self.team, is_team_owner=True)
        self.tester = User.objects.create_user('tester-agent', password='pass-123')
        ensure_user_profile(self.tester, role=UserProfile.ROLE_TESTER, team=self.team)
        self.case = AutoApiInfo.objects.create(
            team=self.team,
            name='agent-case',
            group='agent',
            host='http://example.com',
            uri='/health',
            method='GET',
            assertion=200,
        )

    def _auth(self, token):
        return {'HTTP_AUTHORIZATION': f'Bearer {token}'}

    def test_bearer_token_auth_and_scope_enforcement(self):
        raw, _row = create_api_token(self.tester, 'read-only', [SCOPE_CASE_READ])
        response = self.client.get('/api/getApiCaseList', **self._auth(raw))
        self.assertEqual(response.status_code, 200)

        denied = self.client.post(
            '/api/delApiCase',
            data=json.dumps({'name': 'agent-case'}),
            content_type='application/json',
            **self._auth(raw),
        )
        self.assertEqual(denied.status_code, 403)

        delete_raw, _ = create_api_token(self.tester, 'delete', [SCOPE_CASE_READ, SCOPE_CASE_DELETE])
        ok = self.client.post(
            '/api/delApiCase',
            data=json.dumps({'name': 'agent-case'}),
            content_type='application/json',
            **self._auth(delete_raw),
        )
        self.assertEqual(ok.status_code, 200)
        self.assertFalse(AutoApiInfo.objects.filter(name='agent-case').exists())

    def test_validate_case(self):
        self.client.login(username='tester-agent', password='pass-123')
        response = self.client.post(
            '/api/autoApi/validateCase',
            data=json.dumps({
                'name': 'bad-case',
                'host': 'http://example.com',
                'uri': '',
                'method': 'GET',
            }),
            content_type='application/json',
        )
        payload = json.loads(response.content)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(payload['data']['valid'])
        self.assertTrue(any(item['path'].endswith('.uri') for item in payload['data']['errors']))

    def test_execute_returns_run_id_and_get_run(self):
        execute_raw, _ = create_api_token(
            self.tester,
            'execute',
            [SCOPE_CASE_READ, SCOPE_CASE_EXECUTE],
        )
        AutoApiInfo.objects.create(
            team=self.team,
            name='run-case',
            group='agent',
            host='http://example.com',
            uri='/health',
            method='GET',
            assertion=200,
        )

        def _run_inline(target=None, args=(), kwargs=None, **_thread_kwargs):
            thread = MagicMock()

            def start():
                if target is not None:
                    target(*args, **(kwargs or {}))

            thread.start = start
            return thread

        with patch('app.views.auto_api_views.threading.Thread', side_effect=_run_inline):
            with patch('app.auto_api.http_client.CaseHttpClient.request') as mock_request, self.captureOnCommitCallbacks(execute=True):
                mock_request.return_value = {
                    'ok': True,
                    'status_code': 200,
                    'json': {'ok': True},
                    'error': None,
                }
                started = self.client.post(
                    '/api/singleInterfaceTest',
                    data=json.dumps({'name': 'run-case'}),
                    content_type='application/json',
                    **self._auth(execute_raw),
                )
        payload = json.loads(started.content)
        run_id = payload['data']['run_id']
        self.assertTrue(run_id)

        final = json.loads(self.client.get(f'/api/autoApi/run/{run_id}', **self._auth(execute_raw)).content)
        self.assertEqual(final['data']['status'], 'finished')
        self.assertIsInstance(final['data']['summary'], dict)
        run = AutoApiRun.objects.get(id=run_id)
        self.assertTrue(run.summary.startswith('{'))

    def test_admin_token_crud(self):
        self.client.login(username='admin-agent', password='pass-123')
        created = self.client.post(
            '/api/admin/token/create',
            data=json.dumps({
                'user_id': self.tester.id,
                'name': 'cli-token',
                'scopes': [SCOPE_CASE_READ, SCOPE_CASE_WRITE],
            }),
            content_type='application/json',
        )
        payload = json.loads(created.content)
        self.assertEqual(created.status_code, 200)
        self.assertTrue(payload['data']['token'].startswith('tp_'))
        token_id = payload['data']['id']

        listed = json.loads(self.client.get('/api/admin/tokens').content)
        self.assertTrue(any(item['id'] == token_id for item in listed['data']))

        revoked = self.client.post(
            '/api/admin/token/revoke',
            data=json.dumps({'id': token_id}),
            content_type='application/json',
        )
        self.assertEqual(revoked.status_code, 200)
