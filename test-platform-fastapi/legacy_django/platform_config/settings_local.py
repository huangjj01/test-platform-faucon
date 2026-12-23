import os
from pathlib import Path

DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3',
                         'NAME': os.getenv('TP_SQLITE', str(Path(__file__).resolve().parents[1] / 'local.sqlite3'))}}
ENABLE_CONSUL_REGISTER = False
ENABLE_SCHEDULERS = False
SESSION_COOKIE_SECURE = False
ALLOWED_HOSTS = ['localhost','127.0.0.1','testserver']
