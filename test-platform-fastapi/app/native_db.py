"""SQLAlchemy engine and session for the Django-free runtime."""
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    pass


def _engine_kwargs(url):
    kwargs = {'pool_pre_ping': True}
    if url.startswith('sqlite'):
        kwargs['connect_args'] = {'check_same_thread': False}
    return kwargs


engine = create_engine(settings.database_url, **_engine_kwargs(settings.database_url))
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def create_schema():
    """Create missing tables. Existing tables and data are left unchanged."""
    from app.dma.db import Base as DmaBase
    from app.models import native as _native  # noqa: F401

    Base.metadata.create_all(engine)
    DmaBase.metadata.create_all(engine)
