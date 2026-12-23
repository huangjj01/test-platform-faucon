"""FastAPI-only runtime configuration."""
import os
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', extra='ignore')
    app_name: str = 'test-platform'
    run_env: str = 'local'
    infra_mode: str = 'standalone'
    database_url: str = 'sqlite:///./local.sqlite3'
    redis_url: str = 'memory://'
    service_registry: str = 'none'
    config_center: str = 'none'
    cors_origins: str = (
        'http://localhost:30081,http://127.0.0.1:30081,'
        'http://localhost:9528,http://127.0.0.1:9528,'
        'http://localhost:8001,http://127.0.0.1:8001'
    )
    allowed_hosts: str = '*'
    session_cookie: str = 'tp_session'
    session_ttl: int = 86400
    enable_schedulers: bool = True
    consul_host: str = '127.0.0.1'
    consul_port: int = 8500
    consul_dc: str = 'dc1'
    nacos_server: str = '127.0.0.1:8848'
    nacos_namespace: str = ''
    nacos_group: str = 'DEFAULT_GROUP'
    nacos_username: str = ''
    nacos_password: str = ''
    host: str = '127.0.0.1'
    port: int = 8000
    media_root: str = str(BASE_DIR / 'media')
    requests_verify: bool = False
    llm_base_url: str = ''
    llm_api_key: str = ''
    llm_model: str = ''
    llm_timeout_seconds: int = 60
    llm_draft_hourly_limit: int = 20
    bench_http_hosts: str = ''
    bench_kafka_hosts: str = ''
    bench_locust_hosts: str = ''

    @model_validator(mode='after')
    def assemble_database_url(self):
        if os.getenv('DATABASE_URL'):
            return self
        host = os.getenv('DB_HOST')
        if not host:
            return self
        user = os.getenv('DB_USER', 'root')
        password = os.getenv('DB_PASSWORD', '')
        port = os.getenv('DB_PORT', '3306')
        name = os.getenv('DB_NAME', 'test_platform')
        self.database_url = (
            f'mysql+pymysql://{user}:{password}@{host}:{port}/{name}?charset=utf8mb4'
        )
        return self

    @model_validator(mode='after')
    def assemble_redis_url(self):
        if os.getenv('REDIS_URL'):
            return self
        host = os.getenv('REDIS_HOST')
        if not host:
            return self
        port = os.getenv('REDIS_PORT', '6379')
        password = os.getenv('REDIS_PASSWORD', '')
        auth = f':{password}@' if password else ''
        self.redis_url = f'redis://{auth}{host}:{port}/0'
        return self

    @model_validator(mode='after')
    def assemble_nacos(self):
        server = os.getenv('NACOS_SERVER') or os.getenv('REGISTRY_SERVER')
        if server:
            self.nacos_server = server
        namespace = os.getenv('NACOS_NAMESPACE') or os.getenv('REGISTRY_NAMESPACE')
        if namespace:
            self.nacos_namespace = namespace
        group = os.getenv('NACOS_GROUP') or os.getenv('REGISTRY_GROUP')
        if group:
            self.nacos_group = group
        username = os.getenv('NACOS_USERNAME') or os.getenv('REGISTRY_USERNAME')
        if username:
            self.nacos_username = username
        password = os.getenv('NACOS_PASSWORD') or os.getenv('REGISTRY_PASSWORD')
        if password:
            self.nacos_password = password
        return self

    @model_validator(mode='after')
    def assemble_consul_addr(self):
        if os.getenv('CONSUL_HOST'):
            return self
        addr = (os.getenv('CONSUL_HTTP_ADDR') or '').strip()
        if not addr:
            return self
        from urllib.parse import urlparse
        parsed = urlparse(addr if '://' in addr else f'http://{addr}')
        if parsed.hostname:
            self.consul_host = parsed.hostname
        if parsed.port:
            self.consul_port = parsed.port
        return self

    @property
    def LLM_BASE_URL(self):
        return self.llm_base_url

    @property
    def LLM_API_KEY(self):
        return self.llm_api_key

    @property
    def LLM_MODEL(self):
        return self.llm_model

    @property
    def LLM_TIMEOUT_SECONDS(self):
        return self.llm_timeout_seconds

    @property
    def LLM_DRAFT_HOURLY_LIMIT(self):
        return self.llm_draft_hourly_limit

    @property
    def CONSUL_HOST(self):
        return self.consul_host

    @property
    def CONSUL_PORT(self):
        return self.consul_port

    @property
    def CONSUL_DC(self):
        return self.consul_dc

    @property
    def USE_CONSUL(self):
        return self.service_registry == 'consul' or self.infra_mode == 'consul'

    @property
    def MEDIA_ROOT(self):
        return self.media_root

    @property
    def REQUESTS_VERIFY(self):
        return self.requests_verify

    @property
    def ENABLE_SCHEDULERS(self):
        return self.enable_schedulers

    @property
    def INFRA_MODE(self):
        return self.infra_mode

    @property
    def IS_LOCAL(self):
        return self.run_env == 'local'


settings = Settings()
