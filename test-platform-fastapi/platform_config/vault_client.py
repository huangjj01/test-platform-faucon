"""Vault client helper for fetching secrets (e.g. database credentials).

Secrets are read from a HashiCorp Vault KV v2 store. Configuration is provided
via environment variables so that no sensitive values live in the codebase:

    VAULT_ADDR       Vault server address, e.g. https://vault.example.com:8200
    VAULT_TOKEN      Vault token (or provide VAULT_TOKEN_FILE)
    VAULT_TOKEN_FILE Path to a file containing the token (K8s sidecar style)
    VAULT_NAMESPACE  (optional) Vault Enterprise namespace
    VAULT_KV_MOUNT   (optional) KV mount point, defaults to "secret"
    VAULT_SECRET_PATH(optional) Path of the secret holding DB creds,
                     defaults to "pre-fix-admin/database"
    VAULT_VERIFY     (optional) "false" to disable TLS verification

When ``INFRA_MODE=standalone`` (``USE_VAULT`` is false), Vault is not contacted:
an explicit environment variable override (see ``get_secret``) is used, and if
none is set ``default`` is returned.
"""

import os
import logging

from platform_config.env_config import USE_VAULT

logger = logging.getLogger(__name__)

# Cache the fetched secret dict per path so we only hit Vault once per process.
_SECRET_CACHE = {}
_client = None


def _resolve_token():
    """优先读 VAULT_TOKEN；否则读 VAULT_TOKEN_FILE（Vault Agent sidecar 写入的 token 文件）。"""
    token = os.environ.get('VAULT_TOKEN')
    if token:
        return token
    token_file = os.environ.get('VAULT_TOKEN_FILE')
    if token_file and os.path.exists(token_file):
        with open(token_file, 'r', encoding='utf-8') as fh:
            return fh.read().strip()
    return None


def _get_client():
    """Build (once) and return an authenticated hvac client, or None.

    任何一步失败（未配置、hvac 未安装、认证失败）都返回 None 而不抛异常，
    调用方据此降级为默认值。注意失败结果不缓存，后续调用会重试构建。
    """
    global _client
    if _client is not None:
        return _client

    addr = os.environ.get('VAULT_ADDR')
    token = _resolve_token()
    if not addr or not token:
        logger.warning('Vault not configured (missing VAULT_ADDR/VAULT_TOKEN).')
        return None

    try:
        import hvac
    except ImportError:
        logger.error('hvac is not installed; cannot fetch secrets from Vault.')
        return None

    verify_env = os.environ.get('VAULT_VERIFY', 'true').lower()
    verify = verify_env not in ('0', 'false', 'no')

    client = hvac.Client(
        url=addr,
        token=token,
        namespace=os.environ.get('VAULT_NAMESPACE'),
        verify=verify,
    )
    if not client.is_authenticated():
        logger.error('Vault authentication failed for %s', addr)
        return None

    _client = client
    return _client


def _load_secret(path):
    """Return the secret dict stored at ``path`` in the KV v2 mount.

    读取失败时缓存空 dict：同一进程内不会反复请求 Vault，
    但也意味着 Vault 恢复后需要重启进程才能拿到密钥。
    """
    if path in _SECRET_CACHE:
        return _SECRET_CACHE[path]

    client = _get_client()
    if client is None:
        _SECRET_CACHE[path] = {}
        return {}

    mount = os.environ.get('VAULT_KV_MOUNT', 'secret')
    try:
        resp = client.secrets.kv.v2.read_secret_version(
            path=path, mount_point=mount,
        )
        data = resp['data']['data']
    except Exception as exc:  # noqa: BLE001 - log and degrade
        logger.error('Failed to read secret %s from Vault: %s', path, exc)
        data = {}

    _SECRET_CACHE[path] = data
    return data


def get_secret(key, env_var=None, default=None, path=None):
    """Fetch a single secret value.

    Resolution order:
    1. Explicit environment variable override (``env_var``) - useful for CI and
       local development.
    2. Vault (only when ``INFRA_MODE=consul`` / ``USE_VAULT``).
    3. ``default``.
    """
    if env_var and os.environ.get(env_var):
        return os.environ[env_var]

    if not USE_VAULT:
        return default

    secret_path = path or os.environ.get('VAULT_SECRET_PATH', 'pre-fix-admin/database')
    data = _load_secret(secret_path)
    if key in data:
        return data[key]

    logger.warning('Secret key "%s" not found at path "%s"; using default.', key, secret_path)
    return default
