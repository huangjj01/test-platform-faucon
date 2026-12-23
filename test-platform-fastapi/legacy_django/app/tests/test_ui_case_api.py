import json
import os

os.environ.setdefault('RUN_ENV', 'local')

from django.test import Client, TestCase, override_settings

from app.models import UiProject, UiSecret
from app.tests.auto_api_test_utils import create_team_member
from app.models import Team, UserProfile


def _project(name='web-trade', base_url='https://uat.example/trade'):
    return {
        'name': name,
        'base_url': base_url,
        'viewport_width': 1440,
        'viewport_height': 900,
        'login_path': '/login',
    }


def _case(project_id):
    return {
        'name': '登录后下单',
        'group': '交易',
        'project_id': project_id,
        'stop_on_fail': True,
        'steps': [
            {'seq': 1, 'name': '打开登录页', 'action': 'goto', 'spec': {'path': '/login'}},
            {'seq': 2, 'name': '输入账号', 'action': 'fill', 'spec': {
                'locator': {'by': 'testid', 'value': 'account'},
                'value': '${account}',
            }},
        ],
    }


@override_settings(ENABLE_SCHEDULERS=False, ENABLE_CONSUL_REGISTER=False)
class UiCaseApiTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.team_a = Team.objects.create(code='trade', name='交易')
        self.team_b = Team.objects.create(code='payment', name='支付')
        self.dev_a = create_team_member('dev-a', 'pass-123', self.team_a, role=UserProfile.ROLE_DEVELOPER)
        self.tester_a = create_team_member('tester-a', 'pass-123', self.team_a, role=UserProfile.ROLE_TESTER)
        self.tester_b = create_team_member('tester-b', 'pass-123', self.team_b, role=UserProfile.ROLE_TESTER)

    def test_developer_cannot_create_or_run(self):
        self.client.login(username='tester-a', password='pass-123')
        created = self.client.post(
            '/api/ui/projects',
            data=json.dumps(_project()),
            content_type='application/json',
        )
        project_id = json.loads(created.content)['data']['id']
        self.client.put(
            '/api/ui/projects/%s/secrets/account' % project_id,
            data=json.dumps({'value': 'trader'}),
            content_type='application/json',
        )
        saved = self.client.post(
            '/api/ui/cases',
            data=json.dumps(_case(project_id)),
            content_type='application/json',
        )
        case_id = json.loads(saved.content)['data']['id']

        self.client.login(username='dev-a', password='pass-123')
        denied = self.client.post(
            '/api/ui/projects',
            data=json.dumps(_project('other')),
            content_type='application/json',
        )
        self.assertEqual(denied.status_code, 403)
        run = self.client.post('/api/ui/cases/%s/run' % case_id)
        self.assertEqual(run.status_code, 403)
        self.assertIn('申请执行', json.loads(run.content)['message'])

    def test_other_team_case_is_not_found(self):
        self.client.login(username='tester-b', password='pass-123')
        created = self.client.post(
            '/api/ui/projects',
            data=json.dumps(_project('web-pay', 'https://uat.example/pay')),
            content_type='application/json',
        )
        project_id = json.loads(created.content)['data']['id']
        self.client.put(
            '/api/ui/projects/%s/secrets/account' % project_id,
            data=json.dumps({'value': 'trader'}),
            content_type='application/json',
        )
        saved = self.client.post(
            '/api/ui/cases',
            data=json.dumps(_case(project_id)),
            content_type='application/json',
        )
        case_id = json.loads(saved.content)['data']['id']

        self.client.login(username='tester-a', password='pass-123')
        response = self.client.get('/api/ui/cases/%s' % case_id)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(json.loads(response.content)['message'], 'Case not found.')

    def test_get_project_does_not_return_secret_value(self):
        self.client.login(username='tester-a', password='pass-123')
        created = self.client.post(
            '/api/ui/projects',
            data=json.dumps(_project()),
            content_type='application/json',
        )
        project_id = json.loads(created.content)['data']['id']
        self.client.put(
            '/api/ui/projects/%s/secrets/account' % project_id,
            data=json.dumps({'value': 's3cret-value'}),
            content_type='application/json',
        )
        response = self.client.get('/api/ui/projects/%s' % project_id)
        body = response.content.decode('utf-8')
        self.assertNotIn('s3cret-value', body)
        payload = json.loads(response.content)['data']
        self.assertEqual(payload['secret_names'], ['account'])
        self.assertEqual(UiSecret.objects.get(project_id=project_id).value, 's3cret-value')
        self.assertEqual(UiProject.objects.get(id=project_id).base_url, 'https://uat.example/trade')
