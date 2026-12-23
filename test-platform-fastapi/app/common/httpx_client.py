"""httpx helper that survives SOCKS proxy environments without socksio."""
from __future__ import annotations

import httpx


def request(method, url, **kwargs):
    try:
        return httpx.request(method, url, **kwargs)
    except ImportError as exc:
        if 'socks' not in str(exc).lower():
            raise
        fallback = dict(kwargs)
        fallback['trust_env'] = False
        return httpx.request(method, url, **fallback)
