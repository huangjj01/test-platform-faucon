import json
import os
from unittest.mock import MagicMock, patch

os.environ.setdefault('RUN_ENV', 'local')

from django.test import Client, TestCase, override_settings

from app.models import Team, UiCase, UiProject, UiRun, UserProfile
from app.tests.auto_api_test_utils import create_team_member
from app.ui_auto.paths import abs_under_root


class ImmediateThread:
    def __init__(self, target=None, args=(), kwargs=None, daemon=None, name=None):
        self.target = target
        self.args = args
        self.kwargs = kwargs or {}

    def start(self):
        self.target(*self.args, **self.kwargs)


class CaptureThread:
    def __init__(self, target=None, args=(), kwargs=None, daemon=None, name=None):
        self.target = target
        self.args = args
        self.kwargs = kwargs or {}

    def start(self):
        return None


def _result(conclusion):
    return {
        'version': 1,
        'conclusion': conclusion,
        'duration_ms': 10,
        'error': '',
        'steps': [],
    }


@override_settings(ENABLE_SCHEDULERS=False, ENABLE_CONSUL_REGISTER=False)
class UiJobTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.team = Team.objects.create(code='trade', name='交易')
        create_team_member('tester-a', 'pass-123', self.team, role=UserProfile.ROLE_TESTER)
        self.client.login(username='tester-a', password='pass-123')
        self.project = UiProject.objects.create(
            team=self.team,
            name='web-trade',
            base_url='https://uat.example/trade',
        )
        self.case = UiCase.objects.create(
            team=self.team,
            project=self.project,
            name='登录后下单',
            group='交易',
        )
        self.case.steps.create(seq=1, name='打开', action='goto', spec='{"path": "/login"}')

    def _docker(self, conclusion, exit_code):
        container = MagicMock()
        container.id = 'cid-ui-1'
        container.wait.return_value = {'StatusCode': exit_code}

        def run(**kwargs):
            host = next(iter(kwargs['volumes']))
            with open(os.path.join(host, 'result.json'), 'w', encoding='utf-8') as handle:
                json.dump(_result(conclusion), handle)
            return container

        client = MagicMock()
        client.ping.return_value = True
        client.containers.run.side_effect = run
        client.containers.get.return_value = container
        return client, container

    def _assert_case_json_gone(self, run):
        host = abs_under_root(run.artifact_dir)
        self.assertFalse(os.path.exists(os.path.join(host, 'case.json')))
        self.assertFalse(os.path.exists(os.path.join(host, 'storage-state.json')))

    @patch('app.ui_auto.job_runner._ensure_image')
    @patch('app.ui_auto.job_runner._docker_client')
    @patch('app.ui_auto.job_runner.threading.Thread', ImmediateThread)
    def test_success_reads_result_json(self, docker, _image):
        client, _container = self._docker('passed', 0)
        docker.return_value = client
        response = self.client.post('/api/ui/cases/%s/run' % self.case.id)
        self.assertEqual(response.status_code, 200)
        run_id = json.loads(response.content)['data']['run_id']
        run = UiRun.objects.get(id=run_id)
        self.assertEqual(run.status, 'finished')
        self.assertEqual(run.conclusion, 'passed')
        self.case.refresh_from_db()
        self.assertEqual(self.case.status, 'passed')
        kwargs = client.containers.run.call_args.kwargs
        self.assertEqual(kwargs['user'], '0:0')
        self.assertEqual(kwargs['shm_size'], '1g')
        self.assertNotIn('environment', kwargs)
        self._assert_case_json_gone(run)
        listed = self.client.get('/api/ui/runs/%s' % run_id)
        body = json.loads(listed.content)['data']
        self.assertEqual(body['summary']['conclusion'], 'passed')
        self.assertIn('result.json', body['files'])

    @patch('app.ui_auto.job_runner._ensure_image')
    @patch('app.ui_auto.job_runner._docker_client')
    @patch('app.ui_auto.job_runner.threading.Thread', ImmediateThread)
    def test_exit_code_records_failed_conclusion(self, docker, _image):
        client, _container = self._docker('failed', 1)
        docker.return_value = client
        self.client.post('/api/ui/cases/%s/run' % self.case.id)
        self.case.refresh_from_db()
        run = UiRun.objects.get(id=self.case.last_run_id)
        self.assertEqual(run.status, 'finished')
        self.assertEqual(run.conclusion, 'failed')
        self.assertEqual(run.exit_code, 1)
        self.assertEqual(self.case.status, 'failed')
        self._assert_case_json_gone(run)

    @patch('app.ui_auto.job_runner._ensure_image')
    @patch('app.ui_auto.job_runner._docker_client')
    @patch('app.ui_auto.job_runner.threading.Thread', CaptureThread)
    def test_stop_is_not_overwritten_when_the_worker_finishes(self, docker, _image):
        client, container = self._docker('passed', 0)
        docker.return_value = client
        response = self.client.post('/api/ui/cases/%s/run' % self.case.id)
        run_id = json.loads(response.content)['data']['run_id']
        stopped = self.client.post('/api/ui/runs/%s/stop' % run_id)
        self.assertEqual(stopped.status_code, 200)
        from app.ui_auto import job_runner
        run = UiRun.objects.get(id=run_id)
        job_runner._run_and_collect(run.id, abs_under_root(run.artifact_dir), 30)
        run.refresh_from_db()
        self.case.refresh_from_db()
        self.assertEqual(run.status, 'stopped')
        self.assertEqual(run.conclusion, '')
        self.assertEqual(self.case.status, 'stopped')
        self._assert_case_json_gone(run)
        container.kill.assert_called()
