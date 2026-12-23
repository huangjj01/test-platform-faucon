"""Django settings for the slim test platform.

加载顺序：
1. env_config 探测 RUN_ENV / INFRA_MODE（纯 os.environ，无 Django 依赖）。
2. 本文件按"生产安全"的默认值配置一遍（MySQL、DEBUG 关闭、Cookie Secure 等）。
3. 若 IS_LOCAL，最后 ``from settings_local import *`` 覆盖为本地开发配置（SQLite 等）。

密钥类配置（SECRET_KEY、DB 账号密码）统一走 ``get_secret``：
环境变量 > Vault（仅 INFRA_MODE=consul）> 默认值。
"""

import os

from corsheaders.defaults import default_headers


def _bounded_int(raw, default, upper):
    """把环境变量收成 1～upper 的整数。空值或非法值用 default。"""
    text = (raw or '').strip()
    if not text:
        return default
    try:
        value = int(text)
    except (TypeError, ValueError):
        return default
    if value < 1:
        return default
    return min(value, upper)
from platform_config.env_config import (
    INFRA_MODE,
    IS_K8S,
    IS_LOCAL,
    LOCAL_DEFAULTS,
    RUN_ENV,
    USE_CONSUL,
    USE_VAULT,
    get_env,
)
from platform_config.vault_client import get_secret
from platform_config import service_endpoints

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ---------------------------------------------------------------------------
# 安全与访问控制
# ---------------------------------------------------------------------------

# 默认值仅供本地开发；生产必须通过 DJANGO_SECRET_KEY 或 Vault 提供。
SECRET_KEY = get_secret(
    'secret_key',
    env_var='DJANGO_SECRET_KEY',
    default='dev-insecure-secret-key-do-not-use-in-production',
    path='pre-fix-admin/app',
)

# 本地默认开 DEBUG，K8s 默认关；可用 DJANGO_DEBUG 显式覆盖。
DEBUG = os.environ.get(
    'DJANGO_DEBUG',
    'true' if IS_LOCAL else 'false',
).lower() in ('1', 'true', 'yes')

# ALLOWED_HOSTS 逗号分隔；未配置时 DEBUG 放开全部，否则只允许本机。
_allowed = os.environ.get('ALLOWED_HOSTS', '').strip()
if _allowed:
    ALLOWED_HOSTS = [h.strip() for h in _allowed.split(',') if h.strip()]
else:
    ALLOWED_HOSTS = ['*'] if DEBUG else ['localhost', '127.0.0.1']

# 前端常用来源：8000/8001 为本地 runserver / 前端 dev server，
# 30080/30081 为本地 K8s NodePort（见 deploy/k8s/app-service.yaml）。
_DEFAULT_FRONT_ORIGINS = [
    'http://127.0.0.1:8000',
    'http://localhost:8000',
    'http://127.0.0.1:8001',
    'http://localhost:8001',
    'http://127.0.0.1:30080',
    'http://localhost:30080',
    'http://127.0.0.1:30081',
    'http://localhost:30081',
]
# 额外来源（逗号分隔）会同时加入 CSRF 信任列表和 CORS 白名单。
_extra_origins = os.environ.get('EXTRA_TRUSTED_ORIGINS', '').strip()
CSRF_TRUSTED_ORIGINS = list(_DEFAULT_FRONT_ORIGINS)
if _extra_origins:
    CSRF_TRUSTED_ORIGINS += [o.strip() for o in _extra_origins.split(',') if o.strip()]

# ---------------------------------------------------------------------------
# Consul / Redis 地址
# ---------------------------------------------------------------------------

# K8s + consul 模式下 Consul 地址必填；兼容 Spring Cloud 风格的变量名，
# 便于与同集群 Java 服务共用一份 ConfigMap。
if USE_CONSUL and IS_K8S:
    CONSUL_HOST = get_env('CONSUL_HOST') or get_env('spring.cloud.consul.host', required_in_k8s=True)
else:
    CONSUL_HOST = get_env('CONSUL_HOST', LOCAL_DEFAULTS['CONSUL_HOST'])
CONSUL_PORT = int(get_env('CONSUL_PORT', LOCAL_DEFAULTS['CONSUL_PORT']))

REDIS_HOST = get_env('REDIS_HOST', LOCAL_DEFAULTS['REDIS_HOST'])
REDIS_PORT = int(get_env('REDIS_PORT', LOCAL_DEFAULTS['REDIS_PORT']))

# ---------------------------------------------------------------------------
# Session（前端登录态基于 Django Session Cookie）
# ---------------------------------------------------------------------------

SESSION_COOKIE_AGE = 60 * 60 * 24
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
# SESSION_COOKIE_SECURE：显式配置优先；未配置时生产（非 DEBUG）只走 HTTPS。
_secure = os.environ.get('SESSION_COOKIE_SECURE', '').strip().lower()
if _secure in ('1', 'true', 'yes'):
    SESSION_COOKIE_SECURE = True
elif _secure in ('0', 'false', 'no'):
    SESSION_COOKIE_SECURE = False
else:
    SESSION_COOKIE_SECURE = not DEBUG
# 每次请求都续期，实现"24 小时无操作才过期"的滑动窗口。
SESSION_SAVE_EVERY_REQUEST = True

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'rest_framework',
    'corsheaders',
    'app',
    # 定时任务的 job 持久化到 DB（django_apscheduler_djangojob 表）。
    'django_apscheduler',
]

# 只有少数列表接口继承了 DRF 的 APIView；大部分接口是普通 Django 函数视图，
# 不经过下面的认证/权限类，而是由 LoginRequiredMiddleware 统一拦截。
REST_FRAMEWORK = {
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 10,
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework.authentication.SessionAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
    'DEFAULT_RENDERER_CLASSES': [
        'rest_framework.renderers.JSONRenderer',
    ],
    'DEFAULT_PARSER_CLASSES': [
        'rest_framework.parsers.JSONParser',
        'rest_framework.parsers.FormParser',
        'rest_framework.parsers.MultiPartParser',
    ],
}

# 中间件顺序有依赖关系，调整前务必确认：
# - MetricsMiddleware 放最外层，才能统计到包括 401/403 在内的所有请求耗时。
# - BearerTokenMiddleware 必须在 AuthenticationMiddleware 之后，
#   才能用 API Token 对应的用户覆盖 request.user（Session 用户）。
# - LoginRequiredMiddleware 必须在 BearerTokenMiddleware 之后，
#   这样 Token 认证的请求也会被视为已登录。
MIDDLEWARE = [
    'app.metrics.MetricsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'app.middlewares.bearer_token_middleware.BearerTokenMiddleware',
    'app.middlewares.login_required_middleware.LoginRequiredMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

CORS_ALLOW_CREDENTIALS = True
CORS_ALLOW_METHODS = ('DELETE', 'GET', 'OPTIONS', 'PATCH', 'POST', 'PUT')
# 带 cookie 时不要把 Allow-Headers 设成 *，浏览器会直接拦成 Network Error。
CORS_ALLOW_HEADERS = list(default_headers)
CORS_ALLOWED_ORIGINS = list(_DEFAULT_FRONT_ORIGINS)
if _extra_origins:
    CORS_ALLOWED_ORIGINS += [o.strip() for o in _extra_origins.split(',') if o.strip()]
CORS_ALLOW_ALL_ORIGINS = DEBUG

ROOT_URLCONF = 'platform_config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [os.path.join(BASE_DIR, 'templates')],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

STATIC_URL = '/static/'
STATIC_ROOT = os.path.join(BASE_DIR, 'staticfiles')
# 压测上传的 Locust 脚本 / 业务配置文件落在 MEDIA_ROOT 下（见 benchmark_views.upload_file）。
MEDIA_URL = '/media/'
MEDIA_ROOT = os.path.join(BASE_DIR, 'media')

WSGI_APPLICATION = 'platform_config.wsgi.application'

# ---------------------------------------------------------------------------
# 数据库：生产 MySQL；本地由 settings_local 覆盖为 SQLite。
# 驱动是 PyMySQL，在 platform_config/__init__.py 里伪装成 MySQLdb。
# ---------------------------------------------------------------------------

DB_USER = get_secret('username', env_var='DB_USER', default='root')
DB_PASSWORD = get_secret('password', env_var='DB_PASSWORD')
DB_HOST = os.environ.get('DB_HOST', '127.0.0.1')
DB_PORT = int(os.environ.get('DB_PORT', '3306'))
DB_NAME = os.environ.get('DB_NAME', 'test_platform')

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.mysql',
        'NAME': DB_NAME,
        'USER': DB_USER,
        'PASSWORD': DB_PASSWORD,
        'HOST': DB_HOST,
        'PORT': DB_PORT,
        'OPTIONS': {
            'charset': 'utf8mb4',
            'init_command': "SET sql_mode='STRICT_TRANS_TABLES'",
        },
    },
}

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'zh-hans'
TIME_ZONE = 'Asia/Shanghai'
USE_I18N = True
USE_L10N = True
USE_TZ = True

# 只输出到 stdout，由容器运行时 / K8s 收集日志。
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'standard': {
            'format': '%(asctime)s %(levelname)s [%(name)s] %(message)s',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'standard',
        },
    },
    'root': {
        'handlers': ['console'],
        'level': os.environ.get('LOG_LEVEL', 'INFO'),
    },
}

# ---------------------------------------------------------------------------
# 把 env_config 的探测结果挂到 settings 上，业务代码统一用
# getattr(settings, 'USE_CONSUL', False) 这类方式读取，测试时也方便 override_settings。
# ---------------------------------------------------------------------------
IS_LOCAL = IS_LOCAL
IS_K8S = IS_K8S
RUN_ENV = RUN_ENV
INFRA_MODE = INFRA_MODE
USE_CONSUL = USE_CONSUL
USE_VAULT = USE_VAULT
ENABLE_SCHEDULERS = False
ENABLE_CONSUL_REGISTER = USE_CONSUL
# 调用被测接口 / 压测 Agent 时是否校验 TLS 证书（测试环境多为自签证书，默认关闭）。
REQUESTS_VERIFY = service_endpoints.REQUESTS_VERIFY

# 用例草稿生成。三项任一为空则接口返回 503，不调用模型。密钥只放环境变量或 Secret。
LLM_BASE_URL = os.environ.get('LLM_BASE_URL', '').strip().rstrip('/')
LLM_API_KEY = os.environ.get('LLM_API_KEY', '').strip()
LLM_MODEL = os.environ.get('LLM_MODEL', '').strip()
LLM_TIMEOUT_SECONDS = _bounded_int(os.environ.get('LLM_TIMEOUT_SECONDS'), 60, 120)
LLM_DRAFT_HOURLY_LIMIT = _bounded_int(os.environ.get('LLM_DRAFT_HOURLY_LIMIT'), 20, 1000)

# 本地开发配置最后加载，覆盖上面的同名设置。
if IS_LOCAL:
    from platform_config.settings_local import *  # noqa: F401,F403
