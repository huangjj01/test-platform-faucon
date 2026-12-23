import json
import os

os.environ.setdefault('RUN_ENV', 'local')

from unittest.mock import patch

import requests
from django.test import Client, SimpleTestCase, TestCase, override_settings

from app.auth_api_token import create_api_token
from app.auto_api.case_draft import generate_drafts
from app.auto_api.llm_client import LlmError, complete
from app.models import AutoApiInfo, ReviewCase, Team, UserProfile
from app.permissions.scopes import SCOPE_CASE_READ, SCOPE_CASE_WRITE
from app.tests.auto_api_test_utils import create_team_member

LLM = dict(
    ENABLE_SCHEDULERS=False,
    ENABLE_CONSUL_REGISTER=False,
    LLM_BASE_URL='https://llm.example/v1',
    LLM_API_KEY='test-key',
    LLM_MODEL='test-model',
    LLM_TIMEOUT_SECONDS=60,
    LLM_DRAFT_HOURLY_LIMIT=20,
)


class _Response(object):
    def __init__(self, status, body):
        self.status_code = status
        if isinstance(body, str):
            self.text = body
            self._json = None
        else:
            self.text = json.dumps(body)
            self._json = body

    def json(self):
        if self._json is None:
            raise ValueError('not json')
        return self._json


def _completion(content):
    return _Response(200, {'choices': [{'message': {'content': content}}]})


@override_settings(**LLM)
class LlmClientTests(SimpleTestCase):
    def test_strips_json_fence(self):
        content = '```json\n{"cases": [{"name": "a"}]}\n```'
        with patch('app.auto_api.llm_client.requests.post', return_value=_completion(content)):
            parsed = complete([{'role': 'user', 'content': 'hi'}])
        self.assertEqual(parsed['cases'][0]['name'], 'a')

    def test_timeout_detail_has_no_body(self):
        with patch('app.auto_api.llm_client.requests.post', side_effect=requests.Timeout('slow')):
            with self.assertRaises(LlmError) as caught:
                complete([{'role': 'user', 'content': 'hi'}])
        self.assertEqual(caught.exception.detail, 'timeout')

    def test_http_error_uses_status_code(self):
        with patch('app.auto_api.llm_client.requests.post', return_value=_Response(502, 'upstream')):
            with self.assertRaises(LlmError) as caught:
                complete([{'role': 'user', 'content': 'hi'}])
        self.assertEqual(caught.exception.detail, '502')

    def test_response_format_rejected_is_retried_once(self):
        rejected = _Response(400, 'unsupported response_format')
        ok = _completion('{"cases": []}')
        with patch('app.auto_api.llm_client.requests.post', side_effect=[rejected, ok]) as post:
            parsed = complete([{'role': 'user', 'content': 'hi'}])
        self.assertEqual(parsed, {'cases': []})
        self.assertIn('response_format', post.call_args_list[0].kwargs['json'])
        self.assertNotIn('response_format', post.call_args_list[1].kwargs['json'])

    def test_invalid_content_is_invalid_json(self):
        with patch('app.auto_api.llm_client.requests.post', return_value=_completion('not-json')):
            with self.assertRaises(LlmError) as caught:
                complete([{'role': 'user', 'content': 'hi'}])
        self.assertEqual(caught.exception.detail, 'invalid_json')


def _case(name='health', uri='/health', host='http://evil.example', method='GET', headers=None):
    return {
        'name': name,
        'host': host,
        'steps': [{
            'name': 'ping',
            'host': host,
            'uri': uri,
            'method': method,
            'headers': {} if headers is None else headers,
            'query': {},
            'body': {},
            'extracts': [],
            'assertions': [{'type': 'status', 'expect': 200}],
        }],
    }


@override_settings(**LLM)
class CaseDraftViewTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.team = Team.objects.create(code='trade', name='交易')
        self.other = Team.objects.create(code='payment', name='支付')
        self.tester = create_team_member('draft-tester', 'pass-123', self.team, role=UserProfile.ROLE_TESTER)
        self.developer = create_team_member('draft-dev', 'pass-123', self.team, role=UserProfile.ROLE_DEVELOPER)
        self.client.login(username='draft-tester', password='pass-123')
        AutoApiInfo.objects.create(
            team=self.team,
            name='login',
            group='trade',
            host='http://trade.example',
            uri='/own-only',
            method='GET',
        )
        AutoApiInfo.objects.create(
            team=self.other,
            name='foreign',
            group='trade',
            host='http://pay.example',
            uri='/foreign-only',
            method='GET',
        )
        self.review = ReviewCase.objects.create(
            team=self.team,
            title='login',
            precondition='账号已注册',
            priority='P1',
            skill='main',
            steps=json.dumps([{'action': '提交正确密码', 'expected': '进入首页'}], ensure_ascii=False),
            requirement='SECRET-REQ',
            status=ReviewCase.STATUS_ACCEPTED,
        )

    def _body(self, **overrides):
        payload = {
            'review_case_id': self.review.id,
            'group': 'trade',
            'host': 'http://trade.example',
            'spec': '',
        }
        payload.update(overrides)
        return payload

    def _post(self, model_responses, body=None, patch_quota=True):
        if not isinstance(model_responses, list):
            model_responses = [model_responses]
        patchers = [
            patch('app.auto_api.llm_client.complete', side_effect=model_responses),
        ]
        if patch_quota:
            patchers.append(patch('app.auto_api.case_draft.consume_draft_quota'))
        mocks = [item.start() for item in patchers]
        self.addCleanup(lambda started=patchers: [item.stop() for item in started])
        response = self.client.post(
            '/api/autoApi/generateCaseDraft',
            data=json.dumps(body or self._body()),
            content_type='application/json',
        )
        return response, mocks[0]

    def test_disabled_does_not_call_model(self):
        with override_settings(LLM_BASE_URL='', LLM_API_KEY='', LLM_MODEL=''):
            with patch('app.auto_api.llm_client.complete') as complete:
                response = self.client.post(
                    '/api/autoApi/generateCaseDraft',
                    data=json.dumps(self._body()),
                    content_type='application/json',
                )
        self.assertEqual(response.status_code, 503)
        payload = json.loads(response.content)
        self.assertEqual(payload['message'], 'Case draft generation is disabled.')
        complete.assert_not_called()

    def test_developer_is_forbidden(self):
        self.client.login(username='draft-dev', password='pass-123')
        with patch('app.auto_api.llm_client.complete') as complete:
            response = self.client.post(
                '/api/autoApi/generateCaseDraft',
                data=json.dumps(self._body()),
                content_type='application/json',
            )
        self.assertEqual(response.status_code, 403)
        payload = json.loads(response.content)
        self.assertEqual(payload['message'], '开发仅可查看与申请执行。')
        complete.assert_not_called()

    def test_invalid_request_bodies(self):
        cases = [
            {key: value for key, value in self._body().items() if key != 'review_case_id'},
            self._body(host='trade.example'),
            self._body(spec='x' * 30001),
        ]
        with patch('app.auto_api.llm_client.complete') as complete:
            for body in cases:
                response = self.client.post(
                    '/api/autoApi/generateCaseDraft',
                    data=json.dumps(body),
                    content_type='application/json',
                )
                self.assertEqual(response.status_code, 400, body)
                payload = json.loads(response.content)
                self.assertEqual(payload['message'], 'Invalid request body.')
        complete.assert_not_called()

    def test_renames_existing_case_and_keeps_request_host(self):
        before = AutoApiInfo.objects.count()
        response, complete = self._post({'cases': [
            _case(name='login', uri='/orders', host='http://evil.example', method='FOO'),
            _case(name='create-order', uri='/orders', method='post'),
        ]})
        payload = json.loads(response.content)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(payload['data']['valid'])
        self.assertFalse(payload['data']['repaired'])
        self.assertEqual(len(payload['data']['cases']), 1)
        saved = payload['data']['cases'][0]
        self.assertEqual(saved['name'], 'login-2')
        self.assertEqual(saved['renamed_from'], 'login')
        self.assertEqual(saved['host'], 'http://trade.example')
        self.assertEqual(saved['steps'][0]['host'], 'http://trade.example')
        self.assertEqual(saved['steps'][0]['method'], 'GET')
        self.assertEqual(AutoApiInfo.objects.count(), before)
        messages = complete.call_args_list[0].args[0]
        blob = '\n'.join(item['content'] for item in messages)
        self.assertIn('/own-only', blob)
        self.assertNotIn('/foreign-only', blob)
        self.assertIn('提交正确密码', blob)
        self.assertNotIn('SECRET-REQ', blob)

    def test_repairs_once_when_validation_fails(self):
        bad = {'cases': [_case(uri='')]}
        good = {'cases': [_case(name='fixed', uri='/health')]}
        response, complete = self._post([bad, good])
        payload = json.loads(response.content)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(payload['data']['valid'])
        self.assertTrue(payload['data']['repaired'])
        self.assertEqual(payload['data']['cases'][0]['name'], 'login-2')
        self.assertEqual(complete.call_count, 2)
        repair = complete.call_args_list[1].args[0][1]['content']
        self.assertIn('只改错误字段，场景不要增删', repair)
        self.assertIn('uri 不能为空', repair)

    def test_still_invalid_after_repair_returns_errors(self):
        bad = {'cases': [_case(uri='')]}
        response, complete = self._post([bad, bad])
        payload = json.loads(response.content)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(payload['data']['valid'])
        self.assertTrue(payload['data']['repaired'])
        self.assertEqual(payload['data']['cases'], [])
        self.assertTrue(payload['data']['errors'])
        self.assertEqual(complete.call_count, 2)

    def test_model_timeout_does_not_repair(self):
        response, complete = self._post(LlmError('timeout'))
        payload = json.loads(response.content)
        self.assertEqual(response.status_code, 502)
        self.assertEqual(payload['message'], 'Case draft model request failed.')
        self.assertEqual(payload['detail'], 'timeout')
        self.assertEqual(complete.call_count, 1)

    def test_empty_cases_is_model_failure(self):
        response, complete = self._post({'cases': []})
        self.assertEqual(response.status_code, 502)
        payload = json.loads(response.content)
        self.assertEqual(payload['detail'], 'invalid_response')
        self.assertEqual(complete.call_count, 1)

    def test_draft_review_case_is_rejected(self):
        self.review.status = ReviewCase.STATUS_DRAFT
        self.review.save(update_fields=['status'])
        with patch('app.auto_api.llm_client.complete') as complete:
            response = self.client.post(
                '/api/autoApi/generateCaseDraft',
                data=json.dumps(self._body()),
                content_type='application/json',
            )
        self.assertEqual(response.status_code, 400)
        payload = json.loads(response.content)
        self.assertEqual(payload['message'], 'Review case is not accepted.')
        complete.assert_not_called()

    def test_redis_unavailable(self):
        with patch('app.common.redis_client.redis_connection', None):
            with patch('app.auto_api.llm_client.complete') as complete:
                response = self.client.post(
                    '/api/autoApi/generateCaseDraft',
                    data=json.dumps(self._body()),
                    content_type='application/json',
                )
        self.assertEqual(response.status_code, 503)
        payload = json.loads(response.content)
        self.assertEqual(payload['message'], 'Case draft generation is unavailable.')
        complete.assert_not_called()

    def test_rate_limit(self):
        fake = _FakeRedis()
        with override_settings(LLM_DRAFT_HOURLY_LIMIT=1):
            with patch('app.common.redis_client.redis_connection', fake):
                with patch('app.auto_api.llm_client.complete', return_value={'cases': [_case()]}) as complete:
                    first = self.client.post(
                        '/api/autoApi/generateCaseDraft',
                        data=json.dumps(self._body()),
                        content_type='application/json',
                    )
                    second = self.client.post(
                        '/api/autoApi/generateCaseDraft',
                        data=json.dumps(self._body()),
                        content_type='application/json',
                    )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 429)
        payload = json.loads(second.content)
        self.assertEqual(payload['message'], 'Case draft rate limit exceeded.')
        self.assertEqual(complete.call_count, 1)
        self.assertEqual(fake.ttl.get('case-draft:{0}'.format(self.tester.id)), 3600)

    def test_repair_consumes_a_second_quota_slot(self):
        fake = _FakeRedis()
        bad = {'cases': [_case(uri='')]}
        good = {'cases': [_case(name='fixed', uri='/health')]}
        with override_settings(LLM_DRAFT_HOURLY_LIMIT=1):
            with patch('app.common.redis_client.redis_connection', fake):
                with patch('app.auto_api.llm_client.complete', side_effect=[bad, good]) as complete:
                    response = self.client.post(
                        '/api/autoApi/generateCaseDraft',
                        data=json.dumps(self._body()),
                        content_type='application/json',
                    )
        self.assertEqual(response.status_code, 429)
        self.assertEqual(complete.call_count, 1)

    def test_read_token_cannot_generate(self):
        raw, _row = create_api_token(self.tester, 'read-only', [SCOPE_CASE_READ])
        self.client.logout()
        with patch('app.auto_api.llm_client.complete') as complete:
            response = self.client.post(
                '/api/autoApi/generateCaseDraft',
                data=json.dumps(self._body()),
                content_type='application/json',
                HTTP_AUTHORIZATION='Bearer {0}'.format(raw),
            )
        self.assertEqual(response.status_code, 403)
        payload = json.loads(response.content)
        self.assertIn('case:write', payload['message'])
        complete.assert_not_called()

    def test_long_duplicate_name_stays_within_column(self):
        base = 'n' * 100
        result = generate_drafts(
            requirement='检查健康',
            group='trade',
            host='http://trade.example',
            spec='',
            taken_names={base},
            example_steps=None,
            complete=lambda _messages: {'cases': [_case(name=base, uri='/health')]},
        )
        self.assertTrue(result.valid)
        name = result.cases[0]['name']
        self.assertEqual(result.cases[0]['renamed_from'], base)
        self.assertLessEqual(len(name), 100)
        self.assertNotEqual(name, base)
        self.assertTrue(name.endswith('-2'))


class _FakeRedis(object):
    def __init__(self):
        self.store = {}
        self.ttl = {}

    def incr(self, key):
        self.store[key] = self.store.get(key, 0) + 1
        return self.store[key]

    def expire(self, key, seconds):
        self.ttl[key] = seconds
