import os

os.environ.setdefault('RUN_ENV', 'local')

from django.test import SimpleTestCase

from app.ui_auto.validate import validate_case_payload, validate_project_payload


def _case(**overrides):
    payload = {
        'name': '登录后下单',
        'group': '交易',
        'project_id': 1,
        'steps': [
            {'seq': 1, 'name': '打开', 'action': 'goto', 'spec': {'path': '/login'}},
        ],
    }
    payload.update(overrides)
    return payload


class UiValidateTests(SimpleTestCase):
    def test_variable_must_be_defined_before_use(self):
        errors = validate_case_payload(_case(steps=[
            {'seq': 1, 'name': '填', 'action': 'fill', 'spec': {
                'locator': {'by': 'testid', 'value': 'account'},
                'value': '${account}',
            }},
        ]), secret_names=[])
        self.assertTrue(any('account' in item['message'] for item in errors))

    def test_http_extract_is_available_to_later_steps(self):
        errors = validate_case_payload(_case(steps=[
            {'seq': 1, 'name': '查', 'action': 'http', 'spec': {
                'method': 'GET',
                'url': '${base_url}/api/buying-power',
                'extracts': [{'as': 'buyingPower', 'path': 'buyingPower'}],
            }},
            {'seq': 2, 'name': '填', 'action': 'fill', 'spec': {
                'locator': {'by': 'testid', 'value': 'qty'},
                'value': '${buyingPower}',
            }},
        ]), secret_names=['account'], base_url='https://uat.example/trade')
        self.assertEqual(errors, [])

    def test_extract_cannot_reuse_secret_name(self):
        errors = validate_case_payload(_case(steps=[
            {'seq': 1, 'name': '查', 'action': 'http', 'spec': {
                'method': 'GET',
                'url': '${base_url}/api',
                'extracts': [{'as': 'account', 'path': 'id'}],
            }},
        ]), secret_names=['account'], base_url='https://uat.example')
        self.assertTrue(any('重名' in item['message'] for item in errors))

    def test_seq_must_be_contiguous(self):
        errors = validate_case_payload(_case(steps=[
            {'seq': 1, 'name': '打开', 'action': 'goto', 'spec': {'path': '/login'}},
            {'seq': 3, 'name': '再', 'action': 'goto', 'spec': {'path': '/next'}},
        ]), secret_names=[])
        self.assertTrue(any(item['path'] == 'steps' for item in errors))

    def test_absolute_url_host_must_match_base(self):
        errors = validate_case_payload(_case(steps=[
            {'seq': 1, 'name': '打开', 'action': 'goto', 'spec': {'path': 'https://evil.example/login'}},
        ]), secret_names=[], base_url='https://uat.example/trade')
        self.assertTrue(any('host' in item['message'] for item in errors))

    def test_only_chromium_in_slice_one(self):
        errors = validate_case_payload(_case(browser='firefox'), secret_names=[])
        self.assertTrue(any(item['path'] == 'browser' for item in errors))
        project_errors = validate_project_payload({
            'name': 'web',
            'base_url': 'https://uat.example',
            'browser': 'webkit',
        })
        self.assertTrue(any(item['path'] == 'browser' for item in project_errors))

    def test_css_locator_rejects_javascript(self):
        errors = validate_case_payload(_case(steps=[
            {'seq': 1, 'name': '点', 'action': 'click', 'spec': {
                'locator': {'by': 'css', 'value': 'javascript:alert(1)'},
            }},
        ]), secret_names=[])
        self.assertTrue(errors)

    def test_empty_locator_is_rejected(self):
        errors = validate_case_payload(_case(steps=[
            {'seq': 1, 'name': '点', 'action': 'click', 'spec': {
                'locator': {'by': 'testid', 'value': '  '},
            }},
        ]), secret_names=[])
        self.assertTrue(any('value' in item['message'] for item in errors))
