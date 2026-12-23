import json
import os

os.environ.setdefault('RUN_ENV', 'local')

from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings

from app.models import AutoApiExecuteRequest, AutoApiInfo, Team, UserProfile
from app.tests.auto_api_test_utils import create_team_member, ensure_user_profile


@override_settings(ENABLE_SCHEDULERS=False, ENABLE_CONSUL_REGISTER=False)
class AutoApiPermissionTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.team_a = Team.objects.create(code='trade', name='交易')
        self.team_b = Team.objects.create(code='payment', name='支付')

        self.dev_a = create_team_member('dev-a', 'pass-123', self.team_a, role=UserProfile.ROLE_DEVELOPER)
        self.tester_a = create_team_member('tester-a', 'pass-123', self.team_a, role=UserProfile.ROLE_TESTER)
        self.owner_a = create_team_member(
            'owner-a', 'pass-123', self.team_a, role=UserProfile.ROLE_TESTER, is_team_owner=True,
        )
        self.tester_b = create_team_member('tester-b', 'pass-123', self.team_b, role=UserProfile.ROLE_TESTER)

        AutoApiInfo.objects.create(
            team=self.team_a,
            name='login-flow',
            group='core',
            host='http://example.com',
            uri='/login',
            method='GET',
        )
        AutoApiInfo.objects.create(
            team=self.team_b,
            name='login-flow',
            group='core',
            host='http://example.com',
            uri='/pay',
            method='GET',
        )

    def test_same_name_allowed_in_different_teams(self):
        self.assertEqual(AutoApiInfo.objects.filter(name='login-flow').count(), 2)

    def test_developer_cannot_see_other_team_cases(self):
        self.client.login(username='dev-a', password='pass-123')
        response = self.client.get('/api/getApiCaseList')
        payload = json.loads(response.content)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['totalAccount'], 1)
        self.assertEqual(payload['data'][0]['name'], 'login-flow')

    def test_developer_cannot_add_case(self):
        self.client.login(username='dev-a', password='pass-123')
        response = self.client.post(
            '/api/addApiCase',
            data=json.dumps({
                'name': 'new-case',
                'group': 'core',
                'host': 'http://example.com',
                'uri': '/x',
                'method': 'GET',
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 403)

    def test_developer_cannot_execute_directly(self):
        self.client.login(username='dev-a', password='pass-123')
        response = self.client.post(
            '/api/singleInterfaceTest',
            data=json.dumps({'name': 'login-flow'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 403)

    @patch('app.auto_api.http_client.requests.request')
    def test_tester_can_execute_directly(self, mocked_request):
        mocked_request.return_value.status_code = 200
        mocked_request.return_value.json.return_value = {'ok': True}
        self.client.login(username='tester-a', password='pass-123')
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            response = self.client.post(
                '/api/singleInterfaceTest',
                data=json.dumps({'name': 'login-flow'}),
                content_type='application/json',
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(callbacks), 1)

    def test_developer_submit_execute_request(self):
        self.client.login(username='dev-a', password='pass-123')
        response = self.client.post(
            '/api/autoApi/executeRequest',
            data=json.dumps({'type': 'single', 'name': 'login-flow'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        row = AutoApiExecuteRequest.objects.get(applicant=self.dev_a)
        self.assertEqual(row.status, AutoApiExecuteRequest.STATUS_PENDING)

    def test_collaborative_tester_cannot_review(self):
        self.client.login(username='dev-a', password='pass-123')
        self.client.post(
            '/api/autoApi/executeRequest',
            data=json.dumps({'type': 'single', 'name': 'login-flow'}),
            content_type='application/json',
        )
        req = AutoApiExecuteRequest.objects.get(applicant=self.dev_a)
        self.client.login(username='tester-a', password='pass-123')
        response = self.client.post(
            '/api/autoApi/executeRequest/review',
            data=json.dumps({'id': req.id, 'action': 'approve'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 403)

    @patch('app.views.auto_api_execute_request_views.threading.Thread')
    @patch('app.auto_api.http_client.requests.request')
    def test_owner_approve_triggers_run(self, mocked_request, mock_thread):
        mocked_request.return_value.status_code = 200
        mocked_request.return_value.json.return_value = {'ok': True}

        class ImmediateThread:
            def __init__(self, target=None, args=(), kwargs=None, daemon=None, name=None):
                self._target = target
                self._args = args or ()

            def start(self):
                self._target(*self._args)

        mock_thread.side_effect = ImmediateThread

        self.client.login(username='dev-a', password='pass-123')
        self.client.post(
            '/api/autoApi/executeRequest',
            data=json.dumps({'type': 'single', 'name': 'login-flow'}),
            content_type='application/json',
        )
        req = AutoApiExecuteRequest.objects.get(applicant=self.dev_a)
        self.client.login(username='owner-a', password='pass-123')
        response = self.client.post(
            '/api/autoApi/executeRequest/review',
            data=json.dumps({'id': req.id, 'action': 'approve'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        req.refresh_from_db()
        self.assertEqual(req.status, AutoApiExecuteRequest.STATUS_APPROVED)
        case = AutoApiInfo.objects.get(team=self.team_a, name='login-flow')
        self.assertIn(case.status, ('PASS', 'Failed', 'running'))

    def test_user_info_includes_team_fields(self):
        self.client.login(username='owner-a', password='pass-123')
        response = self.client.get('/api/user/info')
        payload = json.loads(response.content)
        self.assertEqual(payload['data']['role'], 'tester')
        self.assertEqual(payload['data']['team_name'], '交易')
        self.assertTrue(payload['data']['is_team_owner'])

    def test_only_one_owner_per_team(self):
        other = User.objects.create_user('owner2', password='pass-123')
        ensure_user_profile(
            other,
            role=UserProfile.ROLE_TESTER,
            team=self.team_a,
            is_team_owner=True,
        )
        self.owner_a.profile.refresh_from_db()
        self.assertFalse(self.owner_a.profile.is_team_owner)
        self.team_a.refresh_from_db()
        self.assertEqual(self.team_a.owner_id, other.id)

    def test_list_without_profile_is_forbidden(self):
        user = User.objects.create_user('noprofile', password='pass-123')
        self.client.login(username='noprofile', password='pass-123')
        response = self.client.get('/api/getApiCaseList')
        self.assertEqual(response.status_code, 403)
