"""接口自动化的执行器。

一条用例的运行顺序（``_run_case``）：

1. 从 CaseRepository 取出运行时步骤（没有步骤行就合成一步）。
2. 用前面步骤提取出的变量渲染 host/uri/headers/query/body（``${name}``）。
3. 发 HTTP 请求，按该步的断言列表判定（status / json / db）。
4. 按 extracts 从响应里取值，写入变量表供后续步骤使用。
5. 把每步报告收成一份 summary，回写用例的 status 和 last_response。

``run_group`` 会给整个分组加 Redis 锁（``apiAuto:{team}:{group}``，1 小时过期），
避免同一分组被并发跑两次。Redis 不可用时 ``exists`` 返回 0，锁形同虚设，请求仍会执行。

视图层先创建 status=running 的 AutoApiRun 再丢进线程；这里收到已有 run 就复用，
不重复建记录。组执行中途抛异常时，只有「自己创建的 run」或「仍是 running」才会改成 failed。
"""

import logging

from django.utils import timezone

from app.auto_api.assertions import apply_extracts, evaluate
from app.auto_api.http_client import CaseHttpClient
from app.auto_api.json_util import dumps_json
from app.auto_api.repository import CaseRepository
from app.auto_api.template import RenderError, render_value
from app.common.redis_client import RedisClient
from app.models import AutoApiInfo, AutoApiRun

logger = logging.getLogger(__name__)
redis_client = RedisClient()


def _get_case(name, team_id=None):
    """按名称取用例。team_id 为空时跨团队查找（管理员执行整组时会这样）。"""
    qs = AutoApiInfo.objects.filter(name=name)
    if team_id is not None:
        qs = qs.filter(team_id=team_id)
    case = qs.first()
    if case is None:
        raise AutoApiInfo.DoesNotExist(name)
    return case


class CaseRunner:
    """同步执行器。HTTP 调用和 DB 断言都在调用线程里完成，视图用 daemon 线程包一层。"""

    def run_group(self, group, team_id=None, accounts=None, trigger='manual', created_by='', stop_on_fail=None, run=None):
        """按创建时间顺序跑完一个分组。``stop_on_fail`` 只作用于单条用例内部的断言，不会中断分组里的后续用例。"""
        lock_key = f'apiAuto:{team_id or "all"}:{group}'
        if redis_client.exists(lock_key):
            logger.info('Skip group %s, already running', group)
            if run is not None:
                run.status = 'failed'
                run.summary = dumps_json({'message': 'Group already running', 'group': group})
                run.finished_at = timezone.now()
                run.save(update_fields=['status', 'summary', 'finished_at'])
            return run
        redis_client.set(lock_key, '1', ex=3600)
        owns_run = run is None
        if run is None:
            run = AutoApiRun.objects.create(
                team_id=team_id,
                group=group,
                trigger=trigger,
                status='running',
                created_by=created_by or (accounts or ''),
            )
        try:
            cases = CaseRepository.list_by_group(group, team_id=team_id)
            summary = []
            for testing in cases:
                status, detail = self.run_case(
                    testing['name'],
                    stop_on_fail=stop_on_fail,
                    team_id=team_id,
                )
                summary.append({'name': testing['name'], 'status': status, 'detail': detail})
            run.status = 'finished'
            run.summary = dumps_json(summary)
            run.finished_at = timezone.now()
            run.save(update_fields=['status', 'summary', 'finished_at'])
            return run
        except Exception:
            logger.exception('Group run failed: %s', group)
            if owns_run or run.status == 'running':
                run.status = 'failed'
                run.finished_at = timezone.now()
                run.save(update_fields=['status', 'finished_at'])
            return run
        finally:
            redis_client.delete(lock_key)

    def run_single(self, name, team_id=None, accounts=None, created_by='', stop_on_fail=None, run=None):
        """跑一条用例并落一条 AutoApiRun。trigger 固定为 single。"""
        owns_run = run is None
        if run is None:
            run = AutoApiRun.objects.create(
                team_id=team_id,
                case_name=name,
                group='',
                trigger='single',
                status='running',
                created_by=created_by or (accounts or ''),
            )
        try:
            status, detail = self.run_case(name, stop_on_fail=stop_on_fail, team_id=team_id)
            run.status = 'finished'
            run.summary = dumps_json({'name': name, 'status': status, 'detail': detail})
            run.finished_at = timezone.now()
            run.save(update_fields=['status', 'summary', 'finished_at'])
            return run
        except Exception:
            logger.exception('Single case run failed: %s', name)
            if owns_run:
                run.status = 'failed'
                run.finished_at = timezone.now()
                run.save(update_fields=['status', 'finished_at'])
            return run

    def run_case(self, name, stop_on_fail=None, team_id=None):
        """跑用例并回写用例头上的 status / last_response。返回 ``(PASS|Failed, 报告)``。

        任何未捕获异常都收成 failed_type=internal 的报告，不向外抛，
        这样分组里一条用例出错不会打断后面的用例。
        """
        case = _get_case(name, team_id=team_id)
        CaseRepository.update_result(case, status='running')
        try:
            return self._run_case(case, stop_on_fail=stop_on_fail)
        except Exception as exc:
            logger.exception('Case run failed: %s', name)
            report = {
                'status_code': None,
                'failed_step': 0,
                'failed_type': 'internal',
                'message': str(exc),
                'assertions': [],
                'steps': [],
            }
            CaseRepository.update_result(case, status='Failed', last_response=report)
            return 'Failed', report

    def _run_case(self, case, stop_on_fail=None):
        """``stop_on_fail is None`` 时用用例自己的配置。任一步未通过则整条用例 Failed。"""
        if stop_on_fail is None:
            stop_on_fail = bool(case.stop_on_fail)
        variables = {}
        step_reports = []
        for step in CaseRepository.list_runtime_steps(case):
            step_reports.append(self._run_step(case, step, variables, stop_on_fail))
        report = _build_report(step_reports, stop_on_fail)
        passed = all(item.get('passed') for item in step_reports) if step_reports else False
        status = 'PASS' if passed else 'Failed'
        CaseRepository.update_result(case, status=status, last_response=report)
        return status, report

    def _run_step(self, case, step, variables, stop_on_fail):
        """跑一步。渲染失败、HTTP 失败都记在这一步上返回，不抛异常。

        断言失败之后仍然尝试提取变量：后面的步骤会因变量缺失而失败，报告里能看到是哪一步断的。
        提取失败会把本步判为失败（failed_type=extract），即使断言已经通过。
        """
        seq = step['seq']
        name = step.get('name') or ''
        report = {
            'seq': seq,
            'name': name,
            'passed': False,
            'skipped': False,
            'status_code': None,
            'failed_step': None,
            'failed_type': None,
            'message': None,
            'extracts': {},
            'assertions': [],
        }
        try:
            headers = render_value(step.get('headers') or {}, variables)
            query = render_value(step.get('query') or {}, variables)
            body = render_value(step.get('body'), variables)
            host = render_value(step.get('host') or '', variables)
            uri = render_value(step.get('uri') or '', variables)
        except RenderError as exc:
            report['failed_step'] = 0
            report['failed_type'] = 'render'
            report['message'] = str(exc)
            return report

        url = f'{str(host).rstrip("/")}{uri}'
        http = CaseHttpClient().request(
            method=step.get('method') or 'GET',
            url=url,
            headers=headers if isinstance(headers, dict) else {},
            params=query if isinstance(query, dict) else {},
            body=body,
        )
        if not http['ok']:
            report['failed_step'] = 0
            report['failed_type'] = 'http'
            report['message'] = http['error']
            return report

        report['status_code'] = http['status_code']
        passed, details, failed_step = evaluate(
            step.get('assertions') or [],
            http['status_code'],
            http['json'],
            stop_on_fail=stop_on_fail,
            variables=variables,
        )
        CaseRepository.save_assertion_results(case, details, step=step.get('model'))
        report['assertions'] = details
        report['failed_step'] = failed_step
        if not passed:
            failed = next((item for item in details if item.get('seq') == failed_step), None)
            report['failed_type'] = (failed or {}).get('type')
            report['message'] = (failed or {}).get('message') or f'step {failed_step} failed'

        extracted, extract_errors = apply_extracts(step.get('extracts') or [], http['json'])
        variables.update(extracted)
        report['extracts'] = extracted
        if extract_errors:
            if passed:
                report['failed_step'] = 0
                report['failed_type'] = 'extract'
                report['message'] = extract_errors[0]
            passed = False
        report['passed'] = passed
        return report


def _build_report(step_reports, stop_on_fail):
    """把每步报告收成用例级报告。

    单步用例把失败断言的序号放到顶层 failed_step（兼容旧前端）；
    多步用例的顶层 failed_step 是失败的步骤序号，断言序号留在 steps 里。
    """
    chain = len(step_reports) > 1
    first_fail = next((item for item in step_reports if not item.get('passed')), None)
    first = step_reports[0] if step_reports else {}
    report = {
        'kind': 'chain' if chain else 'single',
        'stop_on_fail': stop_on_fail,
        'steps': step_reports,
        'status_code': first.get('status_code'),
        'assertions': first.get('assertions') or [],
    }
    if first_fail is None:
        report['failed_step'] = None
        report['failed_type'] = None
        report['message'] = None
        return report
    if chain:
        report['failed_step'] = first_fail.get('seq')
        report['failed_type'] = first_fail.get('failed_type')
        report['message'] = first_fail.get('message') or f'step {first_fail.get("seq")} failed'
        return report
    report['status_code'] = first_fail.get('status_code')
    report['failed_step'] = first_fail.get('failed_step')
    report['failed_type'] = first_fail.get('failed_type')
    report['message'] = first_fail.get('message')
    report['assertions'] = first_fail.get('assertions') or []
    return report
