"""使用现有配置，单独维护 DMA 表的元数据，不自动执行 DDL。"""
from sqlalchemy import JSON, Column, DateTime, Integer, String, func
from sqlalchemy.orm import declarative_base

from app.native_db import SessionLocal as Session
from app.native_db import engine

Base = declarative_base()


def database_url():
    from app.config import settings
    return settings.database_url


class Case(Base):
    __tablename__ = "dma_case"
    id = Column(Integer, primary_key=True)
    owner = Column(Integer, nullable=False, index=True)
    version = Column(Integer, nullable=False)
    name = Column(String(160), nullable=False)
    data = Column(JSON, nullable=False)


class Run(Base):
    __tablename__ = "dma_run"
    id = Column(Integer, primary_key=True)
    owner = Column(Integer, nullable=False, index=True)
    created = Column(DateTime, server_default=func.now())
    state = Column(String(20), nullable=False, index=True)
    snapshot = Column(JSON, nullable=False)
    results = Column(JSON, nullable=False)
