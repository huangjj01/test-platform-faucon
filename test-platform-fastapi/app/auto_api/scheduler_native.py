"""Native APScheduler with SQLAlchemy JobStore."""
import logging
import threading

from app.config import settings
from app.native_db import engine

logger = logging.getLogger(__name__)

_scheduler = None
_lock = threading.Lock()


def get_scheduler():
    global _scheduler
    if _scheduler is not None:
        return _scheduler
    with _lock:
        if _scheduler is not None:
            return _scheduler
        from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
        from apscheduler.schedulers.background import BackgroundScheduler

        scheduler = BackgroundScheduler(job_defaults={
            'max_instances': 1,
            'coalesce': True,
            'replace_existing': True,
        })
        scheduler.add_jobstore(SQLAlchemyJobStore(engine=engine), 'default')
        if not scheduler.running:
            scheduler.start()
        _scheduler = scheduler
        logger.info('API auto scheduler started')
        return _scheduler


def schedule_job_id(team_id, group):
    return f'{team_id or "all"}:{group}'


def add_interval_job(job_id, func, seconds, args):
    if not settings.enable_schedulers:
        raise RuntimeError('Scheduler disabled on this instance')
    scheduler = get_scheduler()
    if scheduler.get_job(job_id):
        raise RuntimeError('The task already exists.')
    scheduler.add_job(func, 'interval', seconds=int(seconds), id=job_id, args=args, replace_existing=False)
    return job_id


def remove_job(job_id):
    if not settings.enable_schedulers:
        raise RuntimeError('Scheduler disabled on this instance')
    scheduler = get_scheduler()
    job = scheduler.get_job(job_id)
    if not job:
        return False
    scheduler.remove_job(job_id)
    return True


def interval_seconds(unit, value):
    unit = str(unit or '').strip().lower()
    value = int(value)
    if unit in ('s', 'sec', 'second', 'seconds'):
        return value
    if unit in ('m', 'min', 'minute', 'minutes'):
        return value * 60
    if unit in ('h', 'hour', 'hours'):
        return value * 3600
    if unit in ('d', 'day', 'days'):
        return value * 86400
    return None
