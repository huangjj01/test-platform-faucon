"""Native FastAPI regression using a temporary SQLite database."""
from __future__ import annotations

import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

_DB_FD, _DB_PATH = tempfile.mkstemp(suffix='.sqlite3')
os.close(_DB_FD)
os.environ['DATABASE_URL'] = f'sqlite:///{_DB_PATH}'
os.environ['REDIS_URL'] = 'memory://'
os.environ['RUN_ENV'] = 'local'
os.environ['INFRA_MODE'] = 'standalone'

from fastapi.testclient import TestClient
from sqlalchemy import inspect, select

from app.main import app
from app.models.native import (
    AuthUser,
    AutoApiRun,
    BenchmarkExecution,
    MockCallMinute,
    Team,
    UserProfile,
)
from app.dma.db import Run as DmaRun
from app.native_auth import hash_password
from app.native_db import SessionLocal, create_schema, engine


def _seed():
    create_schema()
    with SessionLocal.begin() as db:
        if db.scalar(select(Team).where(Team.code == 'default')):
            return
        team = Team(code='default', name='默认团队')
        db.add(team)
        db.flush()
        users = [
            ('admin', 'admin-pass', True, None, False),
            ('tester', 'tester-pass', False, 'tester', True),
            ('dev', 'dev-pass', False, 'developer', False),
        ]
        for username, password, superuser, role, owner in users:
            user = AuthUser(
                username=username,
                password=hash_password(password, iterations=1000, salt='testsalt'),
                is_superuser=superuser,
                is_staff=superuser,
                is_active=True,
                first_name='',
                last_name='',
                email='',
            )
            db.add(user)
            db.flush()
            if role:
                db.add(UserProfile(user_id=user.id, team_id=team.id, role=role, is_team_owner=owner))


class NativeRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _seed()
        cls.client = TestClient(app)

    def login(self, username, password):
        response = self.client.post('/api/user/login', json={'username': username, 'password': password})
        self.assertEqual(response.status_code, 200, response.text)
        return response

    def test_health_and_schema(self):
        self.assertEqual(self.client.get('/health').status_code, 200)
        self.assertEqual(self.client.get('/').json()['runtime'], 'fastapi-only')
        tables = set(inspect(engine).get_table_names())
        for name in (
            'auth_user', 'team', 'user_profile', 'api_token',
            'auto_api_info', 'auto_api_step', 'auto_api_assertion',
            'auto_api_run', 'auto_api_execute_request',
            'mock_api_info', 'benchmark_testing', 'dma_case', 'dma_run',
        ):
            self.assertIn(name, tables)

    def test_login_info_logout(self):
        self.login('admin', 'admin-pass')
        info = self.client.get('/api/user/info')
        self.assertEqual(info.status_code, 200)
        self.assertEqual(info.json()['data']['roles'], ['admin'])
        self.assertIn('avatar', info.json()['data'])
        logout = self.client.post('/api/user/logout')
        self.assertEqual(logout.status_code, 200)
        denied = self.client.get('/api/user/info')
        self.assertEqual(denied.status_code, 401)
        self.assertEqual(denied.json()['code'], 401)

    def test_tester_team_isolation_and_developer_request(self):
        self.login('tester', 'tester-pass')
        created = self.client.post('/api/addApiCase', json={
            'name': 'login-case',
            'group': 'smoke',
            'host': 'http://example.test',
            'uri': '/login',
            'method': 'POST',
            'assertion': 200,
            'steps': [{
                'host': 'http://example.test',
                'uri': '/login',
                'method': 'POST',
                'body': '{"user":"a"}',
                'assertions': [
                    {'type': 'status', 'expect': 200},
                    {'type': 'json', 'path': 'data.token', 'expect': '*'},
                ],
                'extracts': [{'as': 'token', 'path': 'data.token'}],
            }],
        })
        self.assertEqual(created.status_code, 200, created.text)
        listed = self.client.get('/api/getApiCaseList', params={'page': 1, 'size': 10})
        self.assertEqual(listed.status_code, 200)
        self.assertGreaterEqual(listed.json()['totalAccount'], 1)
        self.assertTrue(any(item['name'] == 'login-case' for item in listed.json()['data']))

        self.client.post('/api/user/logout')
        self.login('dev', 'dev-pass')
        denied = self.client.post('/api/addApiCase', json={'name': 'x', 'host': 'h', 'uri': '/'})
        self.assertEqual(denied.status_code, 403)
        requested = self.client.post('/api/autoApi/executeRequest', json={
            'type': 'single',
            'name': 'login-case',
            'remark': 'please run',
        })
        self.assertEqual(requested.status_code, 200, requested.text)
        request_id = requested.json()['data']['id']

        self.client.post('/api/user/logout')
        self.login('tester', 'tester-pass')
        pending = self.client.get('/api/autoApi/executeRequests', params={'scope': 'pending'})
        self.assertEqual(pending.status_code, 200)
        self.assertTrue(any(item['id'] == request_id for item in pending.json()['data']))

    def test_single_case_execution_json_and_db_assert(self):
        self.login('tester', 'tester-pass')
        created = self.client.post('/api/addApiCase', json={
            'name': 'assert-case',
            'group': 'smoke',
            'host': 'http://example.test',
            'uri': '/item',
            'steps': [{
                'host': 'http://example.test',
                'uri': '/item',
                'method': 'GET',
                'assertions': [
                    {'type': 'status', 'expect': 200},
                    {'type': 'json', 'path': 'data.id', 'expect': 7},
                    {'type': 'db', 'sql': "SELECT code FROM team WHERE code = %(code)s", 'params': {'code': 'default'}, 'expect': {'exists': True, 'path': '0.code', 'eq': 'default'}},
                ],
            }],
        })
        self.assertEqual(created.status_code, 200, created.text)
        case_id = created.json()['data']['id']
        fake = Mock()
        fake.status_code = 200
        fake.json.return_value = {'data': {'id': 7}}
        fake.text = '{"data":{"id":7}}'
        with patch('app.auto_executor_native.http_request', return_value=fake) as mocked:
            started = self.client.post('/api/singleInterfaceTest', json={'id': case_id})
            self.assertEqual(started.status_code, 200, started.text)
            run_id = started.json()['data']['run_id']
            payload = None
            for _ in range(20):
                payload = self.client.get(f'/api/autoApi/run/{run_id}').json()['data']
                if payload['status'] == 'finished':
                    break
                time.sleep(0.05)
            self.assertEqual(mocked.call_args[0][1], 'http://example.test/item')
        self.assertEqual(payload['status'], 'finished')
        self.assertEqual(payload['result_status'], 'PASS')
        listed = self.client.get('/api/getApiCaseList', params={'group': 'smoke', 'page': 1, 'size': 10})
        case = next(item for item in listed.json()['data'] if item['name'] == 'assert-case')
        report = case['last_response']
        if isinstance(report, str):
            import json
            report = json.loads(report)
        self.assertEqual(report['kind'], 'single')
        self.assertEqual(report['status_code'], 200)
        self.assertTrue(report['assertions'])

    def test_approval_starts_run(self):
        self.login('dev', 'dev-pass')
        requested = self.client.post('/api/autoApi/executeRequest', json={
            'type': 'single',
            'name': 'login-case',
        })
        if requested.status_code != 200:
            self.login('tester', 'tester-pass')
            self.client.post('/api/addApiCase', json={
                'name': 'login-case',
                'group': 'smoke',
                'host': 'http://example.test',
                'uri': '/login',
            })
            self.client.post('/api/user/logout')
            self.login('dev', 'dev-pass')
            requested = self.client.post('/api/autoApi/executeRequest', json={
                'type': 'single',
                'name': 'login-case',
            })
        self.assertEqual(requested.status_code, 200, requested.text)
        request_id = requested.json()['data']['id']
        self.client.post('/api/user/logout')
        self.login('tester', 'tester-pass')
        fake = Mock()
        fake.status_code = 200
        fake.json.return_value = {'data': {'token': 'abc'}}
        fake.text = '{}'
        with patch('app.auto_executor_native.http_request', return_value=fake):
            reviewed = self.client.post('/api/autoApi/executeRequest/review', json={
                'id': request_id,
                'action': 'approve',
                'message': 'ok',
            })
            self.assertEqual(reviewed.status_code, 200, reviewed.text)
            self.assertEqual(reviewed.json()['data']['status'], 'approved')
            self.assertIsNotNone(reviewed.json()['data']['run_id'])

    def test_token_create_call_revoke(self):
        self.login('admin', 'admin-pass')
        with SessionLocal() as db:
            tester = db.scalar(select(AuthUser).where(AuthUser.username == 'tester'))
            tester_id = tester.id
        created = self.client.post('/api/admin/token/create', json={
            'user_id': tester_id,
            'name': 'ci',
            'scopes': ['case:read'],
        })
        self.assertEqual(created.status_code, 200, created.text)
        raw = created.json()['data']['token']
        token_id = created.json()['data']['id']
        self.client.post('/api/user/logout')
        listed = self.client.get('/api/getApiCaseList', headers={'Authorization': f'Bearer {raw}'})
        self.assertEqual(listed.status_code, 200, listed.text)
        denied = self.client.post(
            '/api/addApiCase',
            json={'name': 'nope', 'host': 'h', 'uri': '/'},
            headers={'Authorization': f'Bearer {raw}'},
        )
        self.assertEqual(denied.status_code, 403)
        self.login('admin', 'admin-pass')
        revoked = self.client.post('/api/admin/token/revoke', json={'id': token_id})
        self.assertEqual(revoked.status_code, 200)
        self.client.post('/api/user/logout')
        after = self.client.get('/api/getApiCaseList', headers={'Authorization': f'Bearer {raw}'})
        self.assertEqual(after.status_code, 401)

    def test_mock_admin_and_public_path(self):
        self.login('admin', 'admin-pass')
        added = self.client.post('/api/mock/mockApiInfo/add', json={
            'path': '/pfa/demo',
            'response': {'ok': True},
            'status': 201,
            'delay': 0,
        })
        self.assertEqual(added.status_code, 200, added.text)
        listed = self.client.get('/api/mock/getMockApiInfo', params={'page': 1, 'size': 10})
        self.assertEqual(listed.status_code, 200)
        self.assertGreaterEqual(listed.json()['data']['totalAccount'], 1)
        served = self.client.get('/pfa/demo')
        self.assertEqual(served.status_code, 201)
        self.assertEqual(served.json(), {'ok': True})
        deleted = self.client.post('/api/mock/mockApiInfo/del', json={'path': '/pfa/demo'})
        self.assertEqual(deleted.status_code, 200)
        missing = self.client.get('/pfa/demo')
        self.assertEqual(missing.status_code, 404)

    def test_benchmark_job_persisted(self):
        self.login('admin', 'admin-pass')
        created = self.client.post('/api/benchmark/jobs', json={
            'name': 'job-a',
            'target': 'http://example.test/health',
            'users': 2,
            'duration': 10,
        })
        self.assertEqual(created.status_code, 202, created.text)
        job_id = created.json()['data']['id']
        listed = self.client.get('/api/benchmark/jobs')
        self.assertTrue(any(item['id'] == job_id for item in listed.json()['data']))
        stopped = self.client.post(f'/api/benchmark/jobs/{job_id}/stop')
        self.assertEqual(stopped.status_code, 200)
        self.assertEqual(stopped.json()['data']['state'], 'STOPPED')

    def test_consul_admin_routes_removed(self):
        self.login('admin', 'admin-pass')
        self.assertEqual(self.client.get('/api/consul/status').status_code, 404)
        self.assertEqual(self.client.post('/api/consul/register', json={}).status_code, 404)

    def test_metrics_and_review_skills(self):
        metrics = self.client.get('/metrics')
        self.assertEqual(metrics.status_code, 200)
        self.login('admin', 'admin-pass')
        skills = self.client.get('/api/autoApi/reviewSkills')
        self.assertEqual(skills.status_code, 200)
        self.assertTrue(any(item['id'] == 'main' for item in skills.json()['data']))
        disabled = self.client.post('/api/autoApi/generateReviewCases', json={
            'requirement': 'login',
            'skills': ['main'],
        })
        self.assertEqual(disabled.status_code, 503)

    def test_group_schedule_and_stop(self):
        self.login('tester', 'tester-pass')
        self.client.post('/api/addApiCase', json={
            'name': 'group-case',
            'group': 'batch',
            'host': 'http://example.test',
            'uri': '/ping',
        })
        fake = Mock()
        fake.status_code = 200
        fake.json.return_value = {'ok': True}
        fake.text = '{"ok":true}'
        with patch('app.auto_executor_native.http_request', return_value=fake):
            started = self.client.post('/api/exeTesting', json={'group': 'batch'})
            self.assertEqual(started.status_code, 200, started.text)
            scheduled = self.client.post('/api/exeTesting', json={
                'group': 'batch',
                'schedule_time': 1,
                'schedule_unit': 'minutes',
            })
            self.assertEqual(scheduled.status_code, 200, scheduled.text)
            stopped = self.client.post('/api/stopTesting', json={'group': 'batch'})
            self.assertEqual(stopped.status_code, 200, stopped.text)

    def test_legacy_benchmark_frontend_paths(self):
        self.login('admin', 'admin-pass')
        added = self.client.post('/benchmark/addBenchmarkTesing', params={'selectedOption': 'http'}, json={
            'name': 'http-case',
            'urls': 'http://127.0.0.1:9/health',
            'threads': '1',
            'duration': '1s',
            'connections': '1',
            'http_type': 'GET',
            'job_cpu_request': '250m',
            'job_cpu_limit': '2',
            'job_memory_request': '256Mi',
            'job_memory_limit': '1Gi',
        })
        self.assertEqual(added.status_code, 200, added.text)
        listed = self.client.get('/benchmark/getBenchmarkTestings', params={'selectedOption': 'http', 'page': 1, 'size': 10})
        self.assertEqual(listed.status_code, 200)
        self.assertGreaterEqual(listed.json()['totalAccount'], 1)
        row = next(item for item in listed.json()['data'] if item['name'] == 'http-case')
        self.assertEqual(row['job_cpu_request'], '250m')
        self.assertEqual(row['job_memory_limit'], '1Gi')
        self.assertNotIn('key', row)
        types = self.client.get('/benchmark/getBenchType')
        self.assertIn('http', types.json()['list'])
        hosts = self.client.get('/benchmark/getBenchmarkHostList')
        self.assertEqual(hosts.json()['list'], ['local-docker'])
        executed = self.client.get('/benchmark/execTesting', params={'name': 'http-case'})
        self.assertEqual(executed.status_code, 200, executed.text)
        self.client.get('/benchmark/sendStop', params={'name': 'http-case'})
        result = self.client.get('/benchmark/getResult', params={'name': 'http-case'})
        self.assertEqual(result.status_code, 200)

    def test_validate_and_extract_stop_on_fail(self):
        self.login('tester', 'tester-pass')
        invalid = self.client.post('/api/autoApi/validateCase', json={'name': 'x'})
        self.assertEqual(invalid.status_code, 200)
        self.assertFalse(invalid.json()['data']['valid'])
        created = self.client.post('/api/addApiCase', json={
            'name': 'chain-case',
            'group': 'chain',
            'stop_on_fail': True,
            'steps': [
                {
                    'host': 'http://example.test',
                    'uri': '/one',
                    'method': 'GET',
                    'extracts': [{'as': 'token', 'path': 'data.token'}],
                    'assertions': [{'type': 'status', 'expect': 200}],
                },
                {
                    'host': 'http://example.test',
                    'uri': '/two/${token}',
                    'method': 'GET',
                    'assertions': [{'type': 'status', 'expect': 200}],
                },
            ],
        })
        self.assertEqual(created.status_code, 200, created.text)
        case_id = created.json()['data']['id']
        first = Mock()
        first.status_code = 500
        first.json.return_value = {'data': {'token': 'abc'}}
        first.text = '{}'
        with patch('app.auto_executor_native.http_request', return_value=first) as mocked:
            started = self.client.post('/api/singleInterfaceTest', json={'id': case_id, 'stop_on_fail': True})
            run_id = started.json()['data']['run_id']
            payload = None
            for _ in range(20):
                payload = self.client.get(f'/api/autoApi/run/{run_id}').json()['data']
                if payload['status'] == 'finished':
                    break
                time.sleep(0.05)
        self.assertEqual(payload['result_status'], 'Failed')
        self.assertEqual(mocked.call_count, 1)

    def test_dashboard_overview_aggregates_automation_benchmark_and_mock(self):
        now = datetime.utcnow()
        with SessionLocal.begin() as db:
            db.add(AutoApiRun(
                team_id=None,
                case_name='dashboard-pass',
                group='dashboard',
                trigger='manual',
                status='finished',
                summary='{"status":"PASS"}',
                started_at=now - timedelta(minutes=5),
                finished_at=now - timedelta(minutes=4),
                created_by='admin',
            ))
            db.add(AutoApiRun(
                team_id=None,
                case_name='dashboard-fail',
                group='dashboard',
                trigger='manual',
                status='finished',
                summary='{"status":"Failed"}',
                started_at=now - timedelta(minutes=3),
                finished_at=now - timedelta(minutes=2),
                created_by='admin',
            ))
            db.add(BenchmarkExecution(
                benchmark_id='bench-1',
                case_name='wrk2-case',
                bench_type='http',
                status='finished',
                started_at=now - timedelta(minutes=6),
                finished_at=now - timedelta(minutes=5),
                duration_seconds=1,
                requests=100,
                rps=100,
                latency_avg_ms=3,
                latency_p95_ms=8,
                error_count=0,
                result_json='{}',
            ))
            db.add(MockCallMinute(
                bucket_start=now.replace(second=0, microsecond=0),
                path='/pfa/order',
                method='GET',
                source='automation',
                status_code=200,
                request_count=5,
                error_count=0,
                total_latency_ms=10,
                max_latency_ms=4,
            ))
            db.add(DmaRun(
                owner=1,
                state='PASSED',
                snapshot=[{'name': 'dma-case'}],
                results=[{'passed': True}],
                created=now - timedelta(minutes=7),
            ))
        self.login('admin', 'admin-pass')
        response = self.client.get('/api/dashboard/overview', params={'range': '7d'})
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()['data']
        self.assertGreaterEqual(data['automation']['total'], 2)
        self.assertGreaterEqual(data['automation']['passed'], 1)
        self.assertGreaterEqual(data['automation']['failed'], 1)
        self.assertGreaterEqual(data['performance']['total'], 1)
        self.assertGreaterEqual(data['performance']['requests'], 100)
        self.assertGreaterEqual(data['dma']['total'], 1)
        self.assertGreaterEqual(data['dma']['passed'], 1)
        self.assertGreaterEqual(data['mock']['calls'], 5)
        self.assertEqual(data['mock']['top_paths'][0]['path'], '/pfa/order')

    def test_mock_call_is_recorded_without_changing_response(self):
        self.login('admin', 'admin-pass')
        added = self.client.post('/api/mock/mockApiInfo/add', json={
            'path': '/pfa/dashboard-metric',
            'response': {'ok': True},
            'status': 200,
        })
        self.assertEqual(added.status_code, 200, added.text)
        response = self.client.get(
            '/pfa/dashboard-metric',
            headers={'X-Test-Platform-Source': 'automation'},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'ok': True})
        from app.mock_metrics import flush_once
        for _ in range(10):
            flush_once(wait_seconds=0.02)
            with SessionLocal() as db:
                row = db.scalar(select(MockCallMinute).where(MockCallMinute.path == '/pfa/dashboard-metric'))
            if row is not None:
                break
            time.sleep(0.02)
        self.assertIsNotNone(row)
        self.assertEqual(row.source, 'automation')
        self.assertEqual(row.request_count, 1)


if __name__ == '__main__':
    unittest.main()
