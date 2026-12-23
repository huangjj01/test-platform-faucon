import json
import os

os.environ.setdefault('RUN_ENV', 'local')

from unittest.mock import patch

from django.test import Client, TestCase, override_settings

from app.models import AutoApiInfo, ReviewCase, Team, UserProfile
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


def _review_case(title='登录成功', skill='main', action='提交正确密码'):
    return {
        'title': title,
        'precondition': '账号已注册',
        'priority': 'P1',
        'skill': skill,
        'steps': [{'action': action, 'expected': '进入首页'}],
    }


@override_settings(**LLM)
class ReviewCaseTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.team = Team.objects.create(code='trade-review', name='交易评审')
        self.other = Team.objects.create(code='pay-review', name='支付评审')
        create_team_member('review-tester', 'pass-123', self.team, role=UserProfile.ROLE_TESTER)
        create_team_member('review-dev', 'pass-123', self.team, role=UserProfile.ROLE_DEVELOPER)
        self.client.login(username='review-tester', password='pass-123')
        ReviewCase.objects.create(
            team=self.other,
            title='别人的用例',
            skill='main',
            steps=json.dumps([{'action': 'OTHER-ACTION', 'expected': '不可见'}], ensure_ascii=False),
            requirement='OTHER-SECRET',
            status=ReviewCase.STATUS_DRAFT,
        )

    def _post_generate(self, model_responses, body=None):
        if not isinstance(model_responses, list):
            model_responses = [model_responses]
        with patch('app.auto_api.llm_client.complete', side_effect=model_responses) as complete, \
                patch('app.auto_api.case_draft.consume_draft_quota'):
            response = self.client.post(
                '/api/autoApi/generateReviewCases',
                data=json.dumps(body or {
                    'requirement': '用户使用正确密码登录后进入首页。',
                    'skills': ['main'],
                }),
                content_type='application/json',
            )
        return response, complete

    def test_lists_builtin_skills_without_model(self):
        with patch('app.auto_api.llm_client.complete') as complete:
            response = self.client.get('/api/autoApi/reviewSkills')
        payload = json.loads(response.content)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [item['id'] for item in payload['data']],
            ['main', 'boundary', 'exception', 'permission'],
        )
        complete.assert_not_called()

    def test_unknown_skill_is_rejected(self):
        with patch('app.auto_api.llm_client.complete') as complete:
            response = self.client.post(
                '/api/autoApi/generateReviewCases',
                data=json.dumps({'requirement': '登录', 'skills': ['nope']}),
                content_type='application/json',
            )
        self.assertEqual(response.status_code, 400)
        complete.assert_not_called()

    def test_generate_saves_draft_and_hides_other_team(self):
        before = AutoApiInfo.objects.count()
        response, complete = self._post_generate({'cases': [_review_case()]})
        payload = json.loads(response.content)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(payload['data']['valid'])
        self.assertEqual(len(payload['data']['cases']), 1)
        saved = payload['data']['cases'][0]
        self.assertEqual(saved['status'], 'draft')
        self.assertEqual(saved['skill'], 'main')
        self.assertEqual(saved['steps'][0]['action'], '提交正确密码')
        self.assertEqual(AutoApiInfo.objects.count(), before)
        blob = '\n'.join(item['content'] for item in complete.call_args.args[0])
        self.assertIn('用户使用正确密码登录后进入首页。', blob)
        self.assertIn('成功路径', blob)

        listed = json.loads(self.client.get('/api/autoApi/reviewCases').content)
        titles = [item['title'] for item in listed['data']]
        self.assertIn('登录成功', titles)
        self.assertNotIn('别人的用例', titles)
        self.assertNotIn('OTHER-SECRET', json.dumps(listed, ensure_ascii=False))

    def test_invalid_model_output_is_not_saved(self):
        bad = {'cases': [_review_case(skill='boundary')]}
        response, complete = self._post_generate([bad, bad])
        payload = json.loads(response.content)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(payload['data']['valid'])
        self.assertTrue(payload['data']['repaired'])
        self.assertEqual(payload['data']['cases'], [])
        self.assertFalse(ReviewCase.objects.filter(team=self.team).exists())
        self.assertEqual(complete.call_count, 2)

    def test_edit_returns_to_draft_and_accept_unlocks_automation_gate(self):
        response, _complete = self._post_generate({'cases': [_review_case()]})
        case_id = json.loads(response.content)['data']['cases'][0]['id']
        accepted = self.client.post(
            '/api/autoApi/reviewCase/decision',
            data=json.dumps({'id': case_id, 'status': 'accepted'}),
            content_type='application/json',
        )
        self.assertEqual(json.loads(accepted.content)['data']['status'], 'accepted')
        edited = self.client.post(
            '/api/autoApi/reviewCase',
            data=json.dumps({
                'id': case_id,
                'title': '登录成功-改',
                'precondition': '账号已注册',
                'priority': 'P0',
                'steps': [{'action': '提交正确密码', 'expected': '进入首页'}],
            }),
            content_type='application/json',
        )
        payload = json.loads(edited.content)
        self.assertEqual(edited.status_code, 200)
        self.assertEqual(payload['data']['status'], 'draft')
        self.assertEqual(payload['data']['title'], '登录成功-改')

    def test_developer_cannot_generate(self):
        self.client.login(username='review-dev', password='pass-123')
        with patch('app.auto_api.llm_client.complete') as complete:
            response = self.client.post(
                '/api/autoApi/generateReviewCases',
                data=json.dumps({'requirement': '登录', 'skills': ['main']}),
                content_type='application/json',
            )
        self.assertEqual(response.status_code, 403)
        complete.assert_not_called()
