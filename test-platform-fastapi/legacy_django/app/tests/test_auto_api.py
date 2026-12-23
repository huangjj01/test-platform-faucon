import os
os.environ.setdefault('RUN_ENV', 'local')

import json
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings

from app.auto_api.assertions import evaluate, normalize_assertions
from app.auto_api.repository import CaseRepository
from app.auto_api.runner import CaseRunner
from app.models import AutoApiAssertion, AutoApiInfo, AutoApiRun, AutoApiStep, UserProfile
from app.tests.auto_api_test_utils import ensure_user_profile, get_or_create_default_team


@override_settings(ENABLE_SCHEDULERS=False, ENABLE_CONSUL_REGISTER=False)
class AutoApiTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.team = get_or_create_default_team()
        self.user = User.objects.create_user('tester', password='pass-123')
        ensure_user_profile(self.user, role=UserProfile.ROLE_TESTER, team=self.team)
        self.client.login(username='tester', password='pass-123')

    def test_create_and_list_case(self):
        response = self.client.post(
            '/api/addApiCase',
            data=json.dumps({
                'name': 'health-check',
                'group': 'core',
                'host': 'http://example.com',
                'uri': '/health',
                'method': 'GET',
                'assertion': 200,
                'headers': {'X-Test': '1'},
                'query': {},
                'body': {},
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        listed = self.client.get('/api/getApiCaseList?group=core')
        payload = json.loads(listed.content)
        self.assertEqual(payload['totalAccount'], 1)
        self.assertEqual(payload['data'][0]['name'], 'health-check')
        first = payload['data'][0]['assertions'][0]
        self.assertEqual(first['type'], 'status')
        self.assertEqual(first['expect'], 200)
        self.assertEqual(first['seq'], 1)
        self.assertEqual(payload['data'][0]['kind'], 'single')
        self.assertEqual(payload['data'][0]['step_count'], 1)
        self.assertEqual(len(payload['data'][0]['steps']), 1)

    def test_create_with_assertions_array(self):
        response = self.client.post(
            '/api/addApiCase',
            data=json.dumps({
                'name': 'order-case',
                'group': 'core',
                'host': 'http://example.com',
                'uri': '/orders',
                'method': 'POST',
                'assertions': [
                    {'type': 'status', 'expect': 200},
                    {'type': 'json', 'path': 'data.id', 'expect': '*'},
                    {
                        'type': 'db',
                        'sql': 'SELECT id FROM auto_api_info WHERE name = %(name)s',
                        'params': {'name': 'order-case'},
                        'expect': {'exists': True},
                    },
                ],
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        case = AutoApiInfo.objects.get(name='order-case')
        self.assertEqual(case.assertion, 200)
        self.assertEqual(case.assertion_data, 'data.id:*')
        rows = list(case.assertion_rows.order_by('seq'))
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[2].type, 'db')
        self.assertEqual(AutoApiAssertion.objects.filter(case=case).count(), 3)

    @patch('app.auto_api.http_client.requests.request')
    def test_execute_updates_result(self, mocked_request):
        mocked_request.return_value.status_code = 200
        mocked_request.return_value.json.return_value = {'code': 'ok'}
        AutoApiInfo.objects.create(
            name='case-a',
            team=self.team,
            group='g1',
            host='http://example.com',
            uri='/ping',
            method='GET',
            assertion=200,
        )
        CaseRunner().run_single('case-a')
        case = AutoApiInfo.objects.get(name='case-a')
        self.assertEqual(case.status, 'PASS')
        self.assertTrue(AutoApiRun.objects.filter(case_name='case-a').exists())

    @patch('app.auto_api.http_client.requests.request')
    def test_nested_assertion_data(self, mocked_request):
        mocked_request.return_value.status_code = 200
        mocked_request.return_value.json.return_value = {'code': 200, 'one': {'test': 'yes'}}
        AutoApiInfo.objects.create(
            name='mock-case',
            team=self.team,
            group='g1',
            host='http://example.com',
            uri='/demo/testing',
            method='GET',
            assertion=200,
            assertion_data='one.test:yes',
        )
        CaseRunner().run_single('mock-case')
        case = AutoApiInfo.objects.get(name='mock-case')
        self.assertEqual(case.status, 'PASS')

    @patch('app.auto_api.http_client.requests.request')
    def test_nested_list_assertion_data(self, mocked_request):
        mocked_request.return_value.status_code = 200
        mocked_request.return_value.json.return_value = {
            'data': {'items': [{'id': 1}, {'id': 2}]},
        }
        AutoApiInfo.objects.create(
            name='list-case',
            team=self.team,
            group='g1',
            host='http://example.com',
            uri='/demo/list',
            method='GET',
            assertion=200,
            assertion_data='data.items.1.id:2',
        )
        CaseRunner().run_single('list-case')
        self.assertEqual(AutoApiInfo.objects.get(name='list-case').status, 'PASS')

    @patch('app.auto_api.http_client.requests.request')
    def test_db_exists_assertion(self, mocked_request):
        mocked_request.return_value.status_code = 200
        mocked_request.return_value.json.return_value = {'data': {'name': 'db-case'}}
        case = AutoApiInfo.objects.create(
            name='db-case',
            team=self.team,
            group='g1',
            host='http://example.com',
            uri='/orders',
            method='POST',
        )
        CaseRepository.replace_assertions(case, [
            {'type': 'status', 'expect': 200},
            {'type': 'json', 'path': 'data.name', 'expect': '*'},
            {
                'type': 'db',
                'sql': 'SELECT name FROM auto_api_info WHERE name = %(name)s',
                'params': {'name': '$response.data.name'},
                'expect': {'exists': True},
            },
        ])
        CaseRunner().run_single('db-case')
        case = AutoApiInfo.objects.get(name='db-case')
        self.assertEqual(case.status, 'PASS')
        report = json.loads(case.last_response)
        self.assertIsNone(report['failed_step'])
        self.assertTrue(report['assertions'][2]['passed'])
        self.assertTrue(case.assertion_rows.get(seq=3).last_passed)

    @patch('app.auto_api.http_client.requests.request')
    def test_failed_step_is_reported(self, mocked_request):
        mocked_request.return_value.status_code = 200
        mocked_request.return_value.json.return_value = {'one': {'test': 'no'}}
        case = AutoApiInfo.objects.create(
            name='fail-step',
            team=self.team,
            group='g1',
            host='http://example.com',
            uri='/demo/testing',
            method='GET',
        )
        CaseRepository.replace_assertions(case, [
            {'type': 'status', 'expect': 200},
            {'type': 'json', 'path': 'one.test', 'expect': 'yes'},
        ])
        CaseRunner().run_single('fail-step')
        case.refresh_from_db()
        self.assertEqual(case.status, 'Failed')
        report = json.loads(case.last_response)
        self.assertEqual(report['failed_step'], 2)
        self.assertEqual(report['failed_type'], 'json')
        self.assertTrue(case.assertion_rows.get(seq=1).last_passed)
        self.assertFalse(case.assertion_rows.get(seq=2).last_passed)

    @patch('app.auto_api.http_client.requests.request')
    def test_stop_on_fail_skips_remaining(self, mocked_request):
        mocked_request.return_value.status_code = 500
        mocked_request.return_value.json.return_value = {'one': {'test': 'yes'}}
        case = AutoApiInfo.objects.create(
            name='stop-fail',
            team=self.team,
            group='g1',
            host='http://example.com',
            uri='/demo/testing',
            method='GET',
            stop_on_fail=True,
        )
        CaseRepository.replace_assertions(case, [
            {'type': 'status', 'expect': 200},
            {'type': 'json', 'path': 'one.test', 'expect': 'yes'},
        ])
        CaseRunner().run_single('stop-fail')
        case.refresh_from_db()
        report = json.loads(case.last_response)
        self.assertEqual(case.status, 'Failed')
        self.assertTrue(report['stop_on_fail'])
        self.assertEqual(report['failed_step'], 1)
        self.assertTrue(report['assertions'][1]['skipped'])
        self.assertIsNone(case.assertion_rows.get(seq=2).last_passed)

    @patch('app.auto_api.http_client.requests.request')
    def test_continue_after_fail(self, mocked_request):
        mocked_request.return_value.status_code = 500
        mocked_request.return_value.json.return_value = {'one': {'test': 'yes'}}
        case = AutoApiInfo.objects.create(
            name='continue-fail',
            team=self.team,
            group='g1',
            host='http://example.com',
            uri='/demo/testing',
            method='GET',
            stop_on_fail=False,
        )
        CaseRepository.replace_assertions(case, [
            {'type': 'status', 'expect': 200},
            {'type': 'json', 'path': 'one.test', 'expect': 'yes'},
        ])
        CaseRunner().run_single('continue-fail', stop_on_fail=False)
        case.refresh_from_db()
        report = json.loads(case.last_response)
        self.assertEqual(report['failed_step'], 1)
        self.assertFalse(report['assertions'][1].get('skipped'))
        self.assertTrue(report['assertions'][1]['passed'])

    def test_db_rejects_non_select(self):
        passed, details, failed_step = evaluate(
            [{
                'type': 'db',
                'sql': 'DELETE FROM auto_api_info WHERE name = %(name)s',
                'params': {'name': 'x'},
                'expect': {'exists': True},
            }],
            200,
            {},
        )
        self.assertFalse(passed)
        self.assertEqual(failed_step, 1)
        self.assertIn('SELECT', details[0]['message'])

    def test_db_rejects_select_without_where(self):
        passed, details, failed_step = evaluate(
            [{
                'type': 'db',
                'sql': 'SELECT * FROM auto_api_info',
                'expect': {'exists': True},
            }],
            200,
            {},
        )
        self.assertFalse(passed)
        self.assertEqual(failed_step, 1)
        self.assertIn('WHERE', details[0]['message'])

    @patch('app.auto_api.http_client.requests.request')
    def test_db_select_star_does_not_stick_running(self, mocked_request):
        mocked_request.return_value.status_code = 200
        mocked_request.return_value.json.return_value = {'ok': True}
        case = AutoApiInfo.objects.create(
            name='datetime-case',
            team=self.team,
            group='g1',
            host='http://example.com',
            uri='/ping',
            method='GET',
        )
        CaseRepository.replace_assertions(case, [
            {'type': 'status', 'expect': 200},
            {
                'type': 'db',
                'sql': "SELECT * FROM auto_api_info WHERE name = 'datetime-case'",
                'expect': {'exists': True},
            },
        ])
        CaseRunner().run_single('datetime-case')
        case.refresh_from_db()
        self.assertEqual(case.status, 'PASS')
        report = json.loads(case.last_response)
        self.assertTrue(report['assertions'][1]['passed'])


    def test_normalize_legacy_json_list(self):
        items = normalize_assertions(None, 200, 'code:ok,success')
        self.assertEqual(items[0], {'type': 'status', 'expect': 200})
        self.assertEqual(items[1]['path'], 'code')
        self.assertEqual(items[1]['expect'], ['ok', 'success'])

    def _fake_response(self, status_code, body):
        response = type('Resp', (), {})()
        response.status_code = status_code
        response.json = lambda: body
        return response

    def test_create_chain_case(self):
        response = self.client.post(
            '/api/addApiCase',
            data=json.dumps({
                'name': 'order-flow',
                'group': 'core',
                'steps': [
                    {
                        'name': '登录',
                        'host': 'http://example.com',
                        'uri': '/login',
                        'method': 'POST',
                        'body': {'user': 'demo'},
                        'extracts': [{'as': 'token', 'path': 'data.token'}],
                        'assertions': [{'type': 'status', 'expect': 200}],
                    },
                    {
                        'name': '下单',
                        'host': 'http://example.com',
                        'uri': '/orders',
                        'method': 'POST',
                        'headers': {'Authorization': 'Bearer ${token}'},
                        'assertions': [
                            {'type': 'status', 'expect': 200},
                            {'type': 'json', 'path': 'data.order_id', 'expect': '*'},
                        ],
                    },
                ],
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        listed = self.client.get('/api/getApiCaseList?group=core')
        payload = json.loads(listed.content)
        row = payload['data'][0]
        self.assertEqual(row['kind'], 'chain')
        self.assertEqual(row['step_count'], 2)
        self.assertEqual(row['uri'], '/login')
        self.assertEqual(row['steps'][1]['name'], '下单')
        self.assertEqual(row['steps'][0]['extracts'][0]['as'], 'token')
        self.assertEqual(len(row['steps'][1]['assertions']), 2)
        self.assertEqual(AutoApiStep.objects.filter(case__name='order-flow').count(), 2)

    @patch('app.auto_api.http_client.requests.request')
    def test_chain_passes_extracted_params(self, mocked_request):
        mocked_request.side_effect = [
            self._fake_response(200, {'data': {'token': 'abc', 'user_id': 9}}),
            self._fake_response(200, {'data': {'order_id': 'o1'}}),
        ]
        self.client.post(
            '/api/addApiCase',
            data=json.dumps({
                'name': 'pass-token',
                'group': 'g1',
                'steps': [
                    {
                        'name': '登录',
                        'host': 'http://example.com',
                        'uri': '/login',
                        'method': 'POST',
                        'extracts': [
                            {'as': 'token', 'path': 'data.token'},
                            {'as': 'userId', 'path': 'data.user_id'},
                        ],
                        'assertions': [{'type': 'status', 'expect': 200}],
                    },
                    {
                        'name': '下单',
                        'host': 'http://example.com',
                        'uri': '/orders/${userId}',
                        'method': 'POST',
                        'headers': {'Authorization': 'Bearer ${token}'},
                        'body': {'user_id': '${userId}'},
                        'assertions': [{'type': 'json', 'path': 'data.order_id', 'expect': '*'}],
                    },
                ],
            }),
            content_type='application/json',
        )
        CaseRunner().run_single('pass-token')
        case = AutoApiInfo.objects.get(name='pass-token')
        self.assertEqual(case.status, 'PASS')
        second = mocked_request.call_args_list[1]
        self.assertEqual(second.kwargs['url'], 'http://example.com/orders/9')
        self.assertEqual(second.kwargs['headers']['Authorization'], 'Bearer abc')
        report = json.loads(case.last_response)
        self.assertEqual(report['kind'], 'chain')
        self.assertIsNone(report['failed_step'])
        self.assertEqual(report['steps'][0]['extracts']['token'], 'abc')
        self.assertTrue(report['steps'][1]['passed'])

    @patch('app.auto_api.http_client.requests.request')
    def test_step_assert_fail_still_runs_next_interface(self, mocked_request):
        mocked_request.side_effect = [
            self._fake_response(500, {'data': {'token': 'abc'}}),
            self._fake_response(200, {'ok': True}),
        ]
        self.client.post(
            '/api/addApiCase',
            data=json.dumps({
                'name': 'continue-chain',
                'group': 'g1',
                'steps': [
                    {
                        'name': '登录',
                        'host': 'http://example.com',
                        'uri': '/login',
                        'method': 'POST',
                        'extracts': [{'as': 'token', 'path': 'data.token'}],
                        'assertions': [{'type': 'status', 'expect': 200}],
                    },
                    {
                        'name': '下单',
                        'host': 'http://example.com',
                        'uri': '/orders',
                        'method': 'GET',
                        'headers': {'Authorization': 'Bearer ${token}'},
                        'assertions': [{'type': 'status', 'expect': 200}],
                    },
                ],
            }),
            content_type='application/json',
        )
        CaseRunner().run_single('continue-chain')
        case = AutoApiInfo.objects.get(name='continue-chain')
        self.assertEqual(case.status, 'Failed')
        self.assertEqual(mocked_request.call_count, 2)
        report = json.loads(case.last_response)
        self.assertEqual(report['failed_step'], 1)
        self.assertEqual(report['failed_type'], 'status')
        self.assertFalse(report['steps'][1]['skipped'])
        self.assertTrue(report['steps'][1]['passed'])
        self.assertEqual(mocked_request.call_args_list[1].kwargs['headers']['Authorization'], 'Bearer abc')

    @patch('app.auto_api.http_client.requests.request')
    def test_missing_var_does_not_send_request(self, mocked_request):
        mocked_request.return_value.status_code = 200
        mocked_request.return_value.json.return_value = {'ok': True}
        self.client.post(
            '/api/addApiCase',
            data=json.dumps({
                'name': 'missing-var',
                'group': 'g1',
                'steps': [
                    {
                        'host': 'http://example.com',
                        'uri': '/ping',
                        'method': 'GET',
                        'assertions': [{'type': 'status', 'expect': 200}],
                    },
                    {
                        'host': 'http://example.com',
                        'uri': '/orders/${token}',
                        'method': 'GET',
                        'assertions': [{'type': 'status', 'expect': 200}],
                    },
                ],
            }),
            content_type='application/json',
        )
        CaseRunner().run_single('missing-var')
        case = AutoApiInfo.objects.get(name='missing-var')
        self.assertEqual(case.status, 'Failed')
        self.assertEqual(mocked_request.call_count, 1)
        report = json.loads(case.last_response)
        self.assertEqual(report['failed_step'], 2)
        self.assertEqual(report['steps'][1]['failed_type'], 'render')
        self.assertIn('token', report['steps'][1]['message'])

