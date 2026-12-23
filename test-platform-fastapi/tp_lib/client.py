"""平台 HTTP API 的 Python 客户端。scripts/tp 和 mcp_server 都通过它访问，不直接拼请求。

地址和令牌默认取 TP_BASE_URL、TP_TOKEN。只使用标准库，方便在没有额外依赖的 CI 里跑。
HTTP 错误会转成 TestPlatformError，body 尽量解析成 JSON 放进 payload。
"""

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request


class TestPlatformError(Exception):
    def __init__(self, message, status_code=None, payload=None):
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload or {}


class TestPlatformClient:
    def __init__(self, base_url=None, token=None, timeout=60):
        self.base_url = (base_url or os.environ.get('TP_BASE_URL') or 'http://127.0.0.1:8000').rstrip('/')
        self.token = token or os.environ.get('TP_TOKEN') or ''
        self.timeout = timeout

    def request(self, method, path, body=None, params=None):
        url = f'{self.base_url}{path}'
        if params:
            query = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
            url = f'{url}?{query}' if query else url
        data = None
        headers = {'Accept': 'application/json'}
        if body is not None:
            data = json.dumps(body).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        if self.token:
            headers['Authorization'] = f'Bearer {self.token}'
        req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode('utf-8')
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode('utf-8', errors='replace')
            try:
                payload = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                payload = {'message': raw}
            message = payload.get('message') or payload.get('msg') or raw or str(exc)
            raise TestPlatformError(message, status_code=exc.code, payload=payload) from exc

    def list_cases(self, group=None, page=1, size=20, team_id=None):
        params = {'page': page, 'size': size}
        if group:
            params['group'] = group
        if team_id is not None:
            params['team_id'] = team_id
        return self.request('GET', '/api/getApiCaseList', params=params)

    def validate_case(self, payload):
        return self.request('POST', '/api/autoApi/validateCase', body=payload)

    def upsert_case(self, payload):
        return self.request('POST', '/api/addApiCase', body=payload)

    def delete_case(self, name):
        return self.request('POST', '/api/delApiCase', body={'name': name})

    def execute_group(self, group, **kwargs):
        body = {'group': group}
        body.update(kwargs)
        return self.request('POST', '/api/exeTesting', body=body)

    def execute_single(self, name, **kwargs):
        body = {'name': name}
        body.update(kwargs)
        return self.request('POST', '/api/singleInterfaceTest', body=body)

    def get_run(self, run_id):
        return self.request('GET', f'/api/autoApi/run/{run_id}')

    def wait_run(self, run_id, interval=1.0, timeout=300):
        """轮询直到 status 变成 finished 或 failed。超时抛 TestPlatformError，不返回最后一次结果。"""
        deadline = time.time() + timeout
        while time.time() < deadline:
            payload = self.get_run(run_id)
            run = (payload.get('data') or {})
            status = run.get('status')
            if status in ('finished', 'failed'):
                return payload
            time.sleep(interval)
        raise TestPlatformError(f'Run {run_id} did not finish within {timeout}s')

    def create_token(self, user_id, name, scopes=None):
        return self.request('POST', '/api/admin/token/create', body={
            'user_id': user_id,
            'name': name,
            'scopes': scopes or [],
        })

    def list_tokens(self):
        return self.request('GET', '/api/admin/tokens')

    def revoke_token(self, token_id):
        return self.request('POST', '/api/admin/token/revoke', body={'id': token_id})
