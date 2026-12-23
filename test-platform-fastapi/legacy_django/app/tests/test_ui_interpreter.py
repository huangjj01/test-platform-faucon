import json
import os

os.environ.setdefault('RUN_ENV', 'local')

from django.test import SimpleTestCase

from app.ui_auto.interpreter import StepFailed, path_has_login, run


class FakeSession:
    def __init__(self):
        self.clicks = 0
        self.filled = []
        self.urls = []
        self.last_extracts = {}
        self.last_screenshot = ''
        self.fail_clicks = 1

    def goto(self, url):
        self.urls.append(url)
        if 'down.example' in url:
            raise Exception('net::ERR_NAME_NOT_RESOLVED')

    def click(self, locator):
        self.clicks += 1
        if self.clicks <= self.fail_clicks:
            raise StepFailed('not visible')

    def fill(self, locator, value):
        self.filled.append((locator, value))

    def press(self, locator, key):
        return None

    def expect_url(self, url):
        return None

    def expect_text(self, text, exact):
        raise StepFailed('expected visible text', expected=text, actual='余额不足')

    def expect_visible(self, locator):
        return None

    def expect_hidden(self, locator):
        return None

    def screenshot(self, seq):
        return 'steps/%s.png' % seq

    def body_text(self):
        return '余额不足'


class _Response:
    def __init__(self, body):
        self.status = 200
        self._body = body

    def read(self, _limit):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


class UiInterpreterTests(SimpleTestCase):
    def test_failure_skips_following_steps(self):
        session = FakeSession()
        result = run({
            'base_url': 'https://uat.example/trade',
            'stop_on_fail': True,
            'case_timeout_s': 30,
            'variables': {},
            'secret_names': [],
            'steps': [
                {'seq': 1, 'name': '断言', 'action': 'expect', 'spec': {'kind': 'text', 'text': '委托已提交'}},
                {'seq': 2, 'name': '下一步', 'action': 'click', 'spec': {'locator': {'by': 'testid', 'value': 'x'}}},
            ],
        }, session, monotonic=_clock([0, 0.1, 0.2, 0.3, 0.4]))
        self.assertEqual(result['conclusion'], 'failed')
        self.assertEqual(result['steps'][0]['status'], 'failed')
        self.assertEqual(result['steps'][0]['actual'], '余额不足')
        self.assertEqual(result['steps'][0]['screenshot'], 'steps/1.png')
        self.assertEqual(result['steps'][1]['status'], 'skipped')
        self.assertEqual(session.clicks, 0)

    def test_http_extract_is_used_by_the_next_fill(self):
        session = FakeSession()
        session.fail_clicks = 0

        def urlopen(_request, timeout=30):
            return _Response(b'{"buyingPower": "12"}')

        result = run({
            'base_url': 'https://uat.example',
            'stop_on_fail': True,
            'case_timeout_s': 30,
            'variables': {},
            'secret_names': [],
            'steps': [
                {'seq': 1, 'name': '查', 'action': 'http', 'spec': {
                    'method': 'GET',
                    'url': '${base_url}/api/buying-power',
                    'extracts': [{'as': 'buyingPower', 'path': 'buyingPower'}],
                }},
                {'seq': 2, 'name': '填', 'action': 'fill', 'spec': {
                    'locator': {'by': 'testid', 'value': 'qty'},
                    'value': '${buyingPower}',
                }},
            ],
        }, session, urlopen=urlopen, monotonic=_clock([0, 0.1, 0.2, 0.3, 0.4, 0.5]))
        self.assertEqual(result['conclusion'], 'passed')
        self.assertEqual(result['steps'][0]['extracts']['buyingPower'], '12')
        self.assertEqual(session.filled, [({'by': 'testid', 'value': 'qty'}, '12')])

    def test_navigation_error_is_environment_failure(self):
        session = FakeSession()
        result = run({
            'base_url': 'https://down.example',
            'stop_on_fail': True,
            'case_timeout_s': 30,
            'variables': {},
            'secret_names': [],
            'steps': [
                {'seq': 1, 'name': '打开', 'action': 'goto', 'spec': {'path': '/'}},
                {'seq': 2, 'name': '下一步', 'action': 'click', 'spec': {'locator': {'by': 'testid', 'value': 'x'}}},
            ],
        }, session, monotonic=_clock([0, 0.1, 0.2, 0.3]))
        self.assertEqual(result['conclusion'], 'env_failed')
        self.assertIn('net::ERR_', result['error'])
        self.assertEqual(len(result['steps']), 1)

    def test_secret_values_are_redacted(self):
        session = FakeSession()

        def urlopen(_request, timeout=30):
            return _Response(b'{"token":"s3cret-value"}')

        result = run({
            'base_url': 'https://uat.example',
            'stop_on_fail': True,
            'case_timeout_s': 30,
            'secret_names': ['password'],
            'variables': {'password': 's3cret-value', 'base_url': 'https://uat.example'},
            'steps': [
                {'seq': 1, 'name': '查', 'action': 'http', 'spec': {
                    'method': 'GET',
                    'url': '${base_url}/api',
                    'extracts': [{'as': 'token', 'path': 'token'}],
                }},
            ],
        }, session, urlopen=urlopen, monotonic=_clock([0, 0.1, 0.2]))
        self.assertEqual(result['conclusion'], 'passed')
        self.assertEqual(result['steps'][0]['extracts']['token'], '***')
        blob = json.dumps(result, ensure_ascii=False)
        self.assertNotIn('s3cret-value', blob)
        self.assertIn('***', blob)

    def test_retry_marks_flaky_when_the_second_attempt_passes(self):
        session = FakeSession()
        session.fail_clicks = 1
        result = run({
            'base_url': 'https://uat.example',
            'stop_on_fail': True,
            'case_timeout_s': 30,
            'variables': {},
            'secret_names': [],
            'steps': [
                {'seq': 1, 'name': '点', 'action': 'click', 'spec': {'locator': {'by': 'testid', 'value': 'go'}}},
            ],
        }, session, monotonic=_clock([0, 0.1, 0.2, 0.3]))
        self.assertEqual(result['conclusion'], 'passed')
        self.assertTrue(result['steps'][0]['flaky'])
        self.assertEqual(session.clicks, 2)

    def test_case_timeout_is_environment_failure(self):
        session = FakeSession()
        result = run({
            'base_url': 'https://uat.example',
            'case_timeout_s': 1,
            'variables': {},
            'secret_names': [],
            'steps': [
                {'seq': 1, 'name': '打开', 'action': 'goto', 'spec': {'path': '/login'}},
            ],
        }, session, monotonic=_clock([0, 5, 6]))
        self.assertEqual(result['conclusion'], 'env_failed')
        self.assertEqual(result['error'], 'case timeout')
        self.assertEqual(session.urls, [])

    def test_login_path_matches_prefix(self):
        self.assertTrue(path_has_login('https://uat.example/login?next=/trade', '/login'))
        self.assertFalse(path_has_login('https://uat.example/trade', '/login'))


def _clock(values):
    stream = iter(values)
    last = 0

    def clock():
        nonlocal last
        try:
            last = next(stream)
        except StopIteration:
            last += 0.01
        return last

    return clock
