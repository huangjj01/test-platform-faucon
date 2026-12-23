"""SQLAlchemy models for the existing platform tables.

Table names, column names, unique constraints and foreign keys follow the
current Django schema so old MySQL data can be read without a rewrite.
UI tables are mapped for baseline completeness; the UI runtime is no longer
maintained.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.native_db import Base


class AuthUser(Base):
    __tablename__ = 'auth_user'

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    password: Mapped[str] = mapped_column(String(128), nullable=False)
    last_login: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    is_superuser: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    username: Mapped[str] = mapped_column(String(150), unique=True, nullable=False)
    first_name: Mapped[str] = mapped_column(String(150), nullable=False, default='')
    last_name: Mapped[str] = mapped_column(String(150), nullable=False, default='')
    email: Mapped[str] = mapped_column(String(254), nullable=False, default='')
    is_staff: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    date_joined: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)

    profile = relationship('UserProfile', back_populates='user', uselist=False)


class Team(Base):
    __tablename__ = 'team'

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    owner_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey('auth_user.id', ondelete='SET NULL'),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)

    members = relationship('UserProfile', back_populates='team')


class UserProfile(Base):
    __tablename__ = 'user_profile'

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey('auth_user.id', ondelete='CASCADE'),
        unique=True,
        nullable=False,
    )
    team_id: Mapped[int] = mapped_column(
        ForeignKey('team.id', ondelete='RESTRICT'),
        nullable=False,
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    is_team_owner: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_time: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow,
    )

    user = relationship('AuthUser', back_populates='profile')
    team = relationship('Team', back_populates='members')


class ApiToken(Base):
    __tablename__ = 'api_token'

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey('auth_user.id', ondelete='CASCADE'),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    token_prefix: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    scopes: Mapped[str] = mapped_column(Text, nullable=False, default='[]')
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_used_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)

    user = relationship('AuthUser')


class AutoApiInfo(Base):
    __tablename__ = 'auto_api_info'
    __table_args__ = (
        UniqueConstraint('team_id', 'name', name='auto_api_info_team_id_name_uniq'),
        Index('auto_api_info_group_idx', 'group'),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    team_id: Mapped[int] = mapped_column(
        ForeignKey('team.id', ondelete='CASCADE'),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    group: Mapped[str] = mapped_column(String(100), nullable=False)
    host: Mapped[str] = mapped_column(String(256), nullable=False)
    uri: Mapped[str] = mapped_column(String(256), nullable=False)
    method: Mapped[str] = mapped_column(String(16), nullable=False, default='GET')
    headers: Mapped[str] = mapped_column(Text, nullable=False, default='')
    query: Mapped[str] = mapped_column(Text, nullable=False, default='')
    body: Mapped[str] = mapped_column(Text, nullable=False, default='')
    assertion: Mapped[int] = mapped_column(Integer, nullable=False, default=200)
    assertion_data: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    assertions: Mapped[str] = mapped_column(Text, nullable=False, default='')
    stop_on_fail: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default='init')
    last_response: Mapped[str] = mapped_column(Text, nullable=False, default='')
    create_time: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    updated_time: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow,
    )

    steps = relationship('AutoApiStep', back_populates='case', cascade='all, delete-orphan')
    assertion_rows = relationship('AutoApiAssertion', back_populates='case', cascade='all, delete-orphan')


class AutoApiStep(Base):
    __tablename__ = 'auto_api_step'
    __table_args__ = (
        UniqueConstraint('case_id', 'seq', name='auto_api_step_case_id_seq_uniq'),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    case_id: Mapped[int] = mapped_column(
        ForeignKey('auto_api_info.id', ondelete='CASCADE'),
        nullable=False,
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False, default='')
    host: Mapped[str] = mapped_column(String(256), nullable=False)
    uri: Mapped[str] = mapped_column(String(256), nullable=False)
    method: Mapped[str] = mapped_column(String(16), nullable=False, default='GET')
    headers: Mapped[str] = mapped_column(Text, nullable=False, default='')
    query: Mapped[str] = mapped_column(Text, nullable=False, default='')
    body: Mapped[str] = mapped_column(Text, nullable=False, default='')
    extracts: Mapped[str] = mapped_column(Text, nullable=False, default='[]')
    updated_time: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow,
    )

    case = relationship('AutoApiInfo', back_populates='steps')
    assertion_rows = relationship('AutoApiAssertion', back_populates='step', cascade='all, delete-orphan')


class AutoApiAssertion(Base):
    __tablename__ = 'auto_api_assertion'
    __table_args__ = (
        UniqueConstraint('step_id', 'seq', name='auto_api_assertion_step_id_seq_uniq'),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    case_id: Mapped[int] = mapped_column(
        ForeignKey('auto_api_info.id', ondelete='CASCADE'),
        nullable=False,
    )
    step_id: Mapped[int] = mapped_column(
        ForeignKey('auto_api_step.id', ondelete='CASCADE'),
        nullable=False,
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    type: Mapped[str] = mapped_column(String(16), nullable=False)
    spec: Mapped[str] = mapped_column(Text, nullable=False, default='{}')
    last_passed: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    last_actual: Mapped[str] = mapped_column(Text, nullable=False, default='')
    last_message: Mapped[str] = mapped_column(String(500), nullable=False, default='')
    updated_time: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow,
    )

    case = relationship('AutoApiInfo', back_populates='assertion_rows')
    step = relationship('AutoApiStep', back_populates='assertion_rows')


class AutoApiRun(Base):
    __tablename__ = 'auto_api_run'
    __table_args__ = (
        Index('auto_api_run_group_idx', 'group'),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    team_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey('team.id', ondelete='SET NULL'),
        nullable=True,
    )
    case_name: Mapped[str] = mapped_column(String(100), nullable=False, default='')
    group: Mapped[str] = mapped_column(String(100), nullable=False)
    trigger: Mapped[str] = mapped_column(String(16), nullable=False, default='manual')
    status: Mapped[str] = mapped_column(String(16), nullable=False, default='running')
    summary: Mapped[str] = mapped_column(Text, nullable=False, default='')
    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default='')


class AutoApiExecuteRequest(Base):
    __tablename__ = 'auto_api_execute_request'

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    team_id: Mapped[int] = mapped_column(
        ForeignKey('team.id', ondelete='CASCADE'),
        nullable=False,
    )
    request_type: Mapped[str] = mapped_column(String(16), nullable=False)
    case_name: Mapped[str] = mapped_column(String(100), nullable=False, default='')
    group: Mapped[str] = mapped_column(String(100), nullable=False, default='')
    stop_on_fail: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    remark: Mapped[str] = mapped_column(String(500), nullable=False, default='')
    status: Mapped[str] = mapped_column(String(16), nullable=False, default='pending')
    applicant_id: Mapped[int] = mapped_column(
        ForeignKey('auth_user.id', ondelete='CASCADE'),
        nullable=False,
    )
    reviewer_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey('auth_user.id', ondelete='SET NULL'),
        nullable=True,
    )
    review_message: Mapped[str] = mapped_column(String(500), nullable=False, default='')
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    run_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey('auto_api_run.id', ondelete='SET NULL'),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)

    applicant = relationship('AuthUser', foreign_keys=[applicant_id])
    reviewer = relationship('AuthUser', foreign_keys=[reviewer_id])
    run = relationship('AutoApiRun')


class ReviewCase(Base):
    __tablename__ = 'review_case'
    __table_args__ = (
        Index('review_case_status_idx', 'status'),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    team_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey('team.id', ondelete='CASCADE'),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    precondition: Mapped[str] = mapped_column(Text, nullable=False, default='')
    priority: Mapped[str] = mapped_column(String(8), nullable=False, default='P1')
    skill: Mapped[str] = mapped_column(String(32), nullable=False)
    steps: Mapped[str] = mapped_column(Text, nullable=False, default='[]')
    requirement: Mapped[str] = mapped_column(Text, nullable=False, default='')
    status: Mapped[str] = mapped_column(String(16), nullable=False, default='draft')
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default='')
    create_time: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    updated_time: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow,
    )


class MockApiInfo(Base):
    __tablename__ = 'mock_api_info'

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    path: Mapped[str] = mapped_column(String(256), unique=True, nullable=False)
    response: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=200)
    delay: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    create_time: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    updated_time: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow,
    )


class MockCallMinute(Base):
    __tablename__ = 'mock_call_minute'
    __table_args__ = (
        UniqueConstraint(
            'bucket_start', 'path', 'method', 'source', 'status_code',
            name='mock_call_minute_bucket_path_source_status_uniq',
        ),
        Index('mock_call_minute_bucket_idx', 'bucket_start'),
        Index('mock_call_minute_path_idx', 'path'),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bucket_start: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    path: Mapped[str] = mapped_column(String(256), nullable=False)
    method: Mapped[str] = mapped_column(String(16), nullable=False, default='GET')
    source: Mapped[str] = mapped_column(String(32), nullable=False, default='manual')
    status_code: Mapped[int] = mapped_column(Integer, nullable=False, default=200)
    request_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    max_latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)


class BenchmarkTesting(Base):
    __tablename__ = 'benchmark_testing'

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    biz_name: Mapped[str] = mapped_column(String(64), nullable=False, default='')
    bench_type: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default='init')
    result: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    msg: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    headers: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    count: Mapped[str] = mapped_column(String(64), nullable=False, default='')
    delay: Mapped[str] = mapped_column(String(64), nullable=False, default='')
    thread_ops: Mapped[str] = mapped_column(String(64), nullable=False, default='')
    topic: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    key: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    http_type: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    file: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    instance: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    threads: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    duration: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    connections: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    qps: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    urls: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    job_cpu_request: Mapped[str] = mapped_column(String(32), nullable=False, default='100m')
    job_cpu_limit: Mapped[str] = mapped_column(String(32), nullable=False, default='1')
    job_memory_request: Mapped[str] = mapped_column(String(32), nullable=False, default='128Mi')
    job_memory_limit: Mapped[str] = mapped_column(String(32), nullable=False, default='512Mi')
    run_id: Mapped[str] = mapped_column(String(64), nullable=False, default='')
    create_time: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    updated_time: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow,
    )


class BenchmarkExecution(Base):
    __tablename__ = 'benchmark_execution'
    __table_args__ = (
        Index('benchmark_execution_started_idx', 'started_at'),
        Index('benchmark_execution_type_status_idx', 'bench_type', 'status'),
        Index('benchmark_execution_run_idx', 'run_id'),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    benchmark_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    run_id: Mapped[str] = mapped_column(String(64), nullable=False, default='')
    case_name: Mapped[str] = mapped_column(String(64), nullable=False, default='')
    bench_type: Mapped[str] = mapped_column(String(64), nullable=False, default='http')
    status: Mapped[str] = mapped_column(String(32), nullable=False, default='running')
    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    duration_seconds: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    requests: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rps: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    latency_avg_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    latency_p95_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    error_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    result_json: Mapped[str] = mapped_column(Text, nullable=False, default='')
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default='')
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)


class BenchmarkBusiness(Base):
    __tablename__ = 'benchmark_business'

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    biz_name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    create_time: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    updated_time: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow,
    )


class BenchmarkBusinessCfg(Base):
    __tablename__ = 'benchmark_business_cfg'
    __table_args__ = (
        Index('benchmark_business_cfg_biz_name_idx', 'biz_name'),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    biz_name: Mapped[str] = mapped_column(String(64), nullable=False)
    path: Mapped[str] = mapped_column(String(256), nullable=False, default='')
    file: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    create_time: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    updated_time: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow,
    )


class BenchmarkWorker(Base):
    __tablename__ = 'benchmark_worker'
    __table_args__ = (
        Index('benchmark_worker_run_id_idx', 'run_id'),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), nullable=False)
    bench_type: Mapped[str] = mapped_column(String(32), nullable=False)
    container_id: Mapped[str] = mapped_column(String(128), nullable=False)
    container_name: Mapped[str] = mapped_column(String(128), nullable=False)
    host: Mapped[str] = mapped_column(String(128), nullable=False)
    port: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default='running')
    create_time: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)


class UiProject(Base):
    __tablename__ = 'ui_project'
    __table_args__ = (
        UniqueConstraint('team_id', 'name', name='ui_project_team_id_name_uniq'),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    team_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('team.id', ondelete='CASCADE'), nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    base_url: Mapped[str] = mapped_column(String(256), nullable=False)
    browser: Mapped[str] = mapped_column(String(16), nullable=False, default='chromium')
    viewport_width: Mapped[int] = mapped_column(Integer, nullable=False, default=1440)
    viewport_height: Mapped[int] = mapped_column(Integer, nullable=False, default=900)
    storage_state: Mapped[str] = mapped_column(String(256), nullable=False, default='')
    login_path: Mapped[str] = mapped_column(String(128), nullable=False, default='')
    headless: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    action_timeout_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=30000)
    case_timeout_s: Mapped[int] = mapped_column(Integer, nullable=False, default=180)


class UiSecret(Base):
    __tablename__ = 'ui_secret'
    __table_args__ = (
        UniqueConstraint('project_id', 'name', name='ui_secret_project_id_name_uniq'),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('ui_project.id', ondelete='CASCADE'), nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    value: Mapped[str] = mapped_column(Text, nullable=False, default='')


class UiRun(Base):
    __tablename__ = 'ui_run'
    __table_args__ = (
        Index('ui_run_status_idx', 'status'),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    team_id: Mapped[Optional[int]] = mapped_column(BigInteger, ForeignKey('team.id', ondelete='SET NULL'), nullable=True)
    case_id: Mapped[Optional[int]] = mapped_column(
        BigInteger,
        ForeignKey('ui_case.id', ondelete='SET NULL', use_alter=True, name='ui_run_case_id_fk'),
        nullable=True,
    )
    case_name: Mapped[str] = mapped_column(String(100), nullable=False, default='')
    group: Mapped[str] = mapped_column(String(100), nullable=False, default='')
    trigger: Mapped[str] = mapped_column(String(16), nullable=False, default='single')
    status: Mapped[str] = mapped_column(String(16), nullable=False, default='running')
    conclusion: Mapped[str] = mapped_column(String(16), nullable=False, default='')
    summary: Mapped[str] = mapped_column(Text, nullable=False, default='')
    artifact_dir: Mapped[str] = mapped_column(String(256), nullable=False, default='')
    exit_code: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    container_id: Mapped[str] = mapped_column(String(128), nullable=False, default='')
    container_name: Mapped[str] = mapped_column(String(128), nullable=False, default='')
    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default='')


class UiCase(Base):
    __tablename__ = 'ui_case'
    __table_args__ = (
        UniqueConstraint('team_id', 'name', name='ui_case_team_id_name_uniq'),
        Index('ui_case_group_idx', 'group'),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    team_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('team.id', ondelete='CASCADE'), nullable=False)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('ui_project.id', ondelete='RESTRICT'), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    group: Mapped[str] = mapped_column(String(100), nullable=False, default='')
    browser: Mapped[str] = mapped_column(String(16), nullable=False, default='')
    stop_on_fail: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default='init')
    last_run_id: Mapped[Optional[int]] = mapped_column(
        BigInteger,
        ForeignKey('ui_run.id', ondelete='SET NULL', use_alter=True, name='ui_case_last_run_id_fk'),
        nullable=True,
    )


class UiStep(Base):
    __tablename__ = 'ui_step'
    __table_args__ = (
        UniqueConstraint('case_id', 'seq', name='ui_step_case_id_seq_uniq'),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    case_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('ui_case.id', ondelete='CASCADE'), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False, default='')
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    spec: Mapped[str] = mapped_column(Text, nullable=False, default='{}')
