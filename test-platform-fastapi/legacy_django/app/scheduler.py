"""接口自动化定时任务的进程内调度器（APScheduler + DjangoJobStore）。

``get_scheduler`` 懒加载且只启动一次，发生在第一次添加或停止定时任务时。
job 存在数据库里，但调度线程在本进程：多副本部署时每个进程都会跑同一批到期任务，
分组锁（runner.run_group）用来挡住重复执行。

settings.ENABLE_SCHEDULERS 目前没有任何代码读取，不能用来关闭调度器。
"""

import logging
import threading

logger = logging.getLogger(__name__)

_scheduler = None
_lock = threading.Lock()


def get_scheduler():
    """返回已启动的调度器。max_instances=1 且 coalesce，堆积的触发合并成一次。"""
    global _scheduler
    if _scheduler is not None:
        return _scheduler
    with _lock:
        if _scheduler is not None:
            return _scheduler
        from apscheduler.schedulers.background import BackgroundScheduler
        from django_apscheduler.jobstores import DjangoJobStore, register_events

        scheduler = BackgroundScheduler(job_defaults={
            'max_instances': 1,
            'coalesce': True,
            'replace_existing': True,
        })
        scheduler.add_jobstore(DjangoJobStore(), 'default')
        register_events(scheduler)
        if not scheduler.running:
            scheduler.start()
        _scheduler = scheduler
        logger.info('API auto scheduler started')
        return _scheduler
