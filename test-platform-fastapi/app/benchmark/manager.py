"""压测用例执行入口，按 bench_type 分发。"""
import json
import logging
import threading
import time

from sqlalchemy import select

from app.benchmark import docker_scale, job_runner
from app.benchmark.kafka_agent import KafkaBenchRequest
from app.benchmark.kafka_job import start_kafka_job, stop_kafka_job
from app.benchmark.locust_master import LocustMasterRequest
from app.benchmark.locust_worker import LocustWorkerRequest
from app.benchmark.stop_agent import KafkaStopRequest
from app.common.discovery import list_benchmark_hosts
from app.common.request_client import RequestClient
from app.models.native import BenchmarkTesting
from app.native_db import SessionLocal
from app.native_redis import redis_connection

logger = logging.getLogger(__name__)


class BenchmarkManager:
    def exec_testing(self, name):
        testing_detail = self.get_testing(name)
        if not testing_detail:
            return False
        bench_type = testing_detail['bench_type']
        if bench_type == 'http':
            return self._exec_http(name, testing_detail)
        if bench_type == 'kafka':
            return self._exec_kafka(testing_detail)
        if bench_type == 'locust':
            return self._exec_locust(name, testing_detail)
        return False

    def _exec_http(self, name, testing_detail):
        if self.is_running(name):
            raise RuntimeError('执行中，不能重复执行')
        return job_runner.start_http_job(name, testing_detail)

    def _exec_kafka(self, testing_detail):
        if job_runner._executor_mode() == 'kubernetes':
            return start_kafka_job(testing_detail['name'], testing_detail)
        instance = testing_detail['instance']
        if instance not in self.get_host_go():
            return False
        headers = testing_detail.get('headers')
        if isinstance(headers, str) and headers:
            try:
                headers = json.loads(headers)
            except ValueError:
                headers = {}
        elif not isinstance(headers, dict):
            headers = {}
        request = KafkaBenchRequest(host=instance)
        request.set_topic(testing_detail['topic'])
        request.set_key(testing_detail['key'])
        request.set_numberofcycles(testing_detail['count'] or 0)
        request.set_delay(testing_detail['delay'] or 0)
        request.set_msg(testing_detail['msg'])
        request.set_headers(headers)
        request.set_thread_ops(testing_detail['thread_ops'] or 1)
        if str(testing_detail.get('count') or '0') == '0':
            self.update_testing_state(testing_detail.get('name') or '', state='running')
        RequestClient.execute(request)
        return True

    def _exec_locust(self, name, testing_detail):
        instance = testing_detail['instance']
        instance_list = self.get_host_locust()
        if instance not in instance_list:
            return False
        self.update_testing_state(name, state='running')
        thread = threading.Thread(
            target=self.locust_exc,
            args=(name, testing_detail['file'], instance, testing_detail['biz_name']),
            daemon=True,
        )
        thread.start()
        return True

    def locust_exc(self, name, file, instance, biz_name):
        master = LocustMasterRequest(host=instance)
        master.set_name(name)
        master.set_host(instance)
        master.set_file(file)
        master.set_biz_name(biz_name)
        RequestClient.execute(master)
        time.sleep(1)
        for host in self.get_host_locust():
            if host == instance:
                continue
            worker = LocustWorkerRequest(host=host)
            worker.set_name(name)
            worker.set_file(file)
            worker.set_master(instance)
            worker.set_biz_name(biz_name)
            RequestClient.execute(worker)
            time.sleep(1)
        redis_connection.set('locust_test', '1')

    def get_testing(self, name):
        with SessionLocal() as db:
            testing = db.scalar(select(BenchmarkTesting).where(BenchmarkTesting.name == name))
            if testing is None:
                return None
            detail = {
                'name': testing.name,
                'threads': testing.threads,
                'duration': testing.duration,
                'connections': testing.connections,
                'qps': testing.qps,
                'urls': testing.urls,
                'instance': testing.instance,
                'bench_type': testing.bench_type,
                'topic': testing.topic,
                'msg': testing.msg,
                'count': testing.count,
                'delay': testing.delay,
                'thread_ops': testing.thread_ops,
                'file': testing.file,
                'biz_name': testing.biz_name,
                'headers': testing.headers,
                'run_id': testing.run_id,
                'status': testing.status,
                'http_type': testing.http_type,
                'job_cpu_request': testing.job_cpu_request,
                'job_cpu_limit': testing.job_cpu_limit,
                'job_memory_request': testing.job_memory_request,
                'job_memory_limit': testing.job_memory_limit,
            }
            if testing.bench_type == 'kafka':
                detail['key'] = testing.key
            return detail

    def finish_testing(self, name):
        testing = self.get_testing(name)
        try:
            redis_connection.delete(name)
            redis_connection.delete('locust_test')
        except Exception:
            logger.debug('redis unlock skipped for %s', name)
        self.update_testing_state(name, state='init')
        if testing and testing.get('run_id') and job_runner._executor_mode() != 'kubernetes':
            docker_scale.cleanup(run_id=testing['run_id'])

    def is_running(self, name):
        try:
            if redis_connection.exists(name):
                return True
        except Exception:
            pass
        testing = self.get_testing(name)
        return bool(testing and testing.get('status') == 'running')

    def send_stop(self, name):
        testing = self.get_testing(name)
        if not testing:
            return False
        if testing['bench_type'] == 'http':
            return job_runner.stop_http_job(name, testing)
        if testing['bench_type'] == 'kafka' and testing.get('run_id') and job_runner._executor_mode() == 'kubernetes':
            return stop_kafka_job(name, testing)
        if testing['bench_type'] == 'kafka' and testing.get('instance'):
            RequestClient.execute(KafkaStopRequest(host=testing['instance']))
        self.finish_testing(name)
        return True

    def update_testing_state(self, name, state=None, result=None, master=None, file=None, run_id=None):
        with SessionLocal.begin() as db:
            obj = db.scalar(select(BenchmarkTesting).where(BenchmarkTesting.name == name))
            if obj is None:
                return
            if state is not None:
                obj.status = state
            if result is not None:
                obj.result = result
            if master == 'del':
                obj.instance = None
            if file is not None:
                obj.file = file
            if run_id is not None:
                obj.run_id = run_id

    def get_host(self):
        return list_benchmark_hosts('http')

    def get_host_go(self):
        return list_benchmark_hosts('kafka')

    def get_host_locust(self):
        return list_benchmark_hosts('locust')

    def get_file(self, name):
        testing = self.get_testing(name)
        return testing.get('file') if testing else None
