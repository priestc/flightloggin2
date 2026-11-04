"""
Simple cache-backed rate limiting for the login and password-reset forms.

Counts are approximate (the cache increment is not atomic on every backend),
which is fine for slowing down password guessing and reset-email spam.
"""
import hashlib

from django.core.cache import cache

LOCAL_PROXIES = ('127.0.0.1', '::1')


def client_ip(request):
    """
    The client's IP address. When the request came through a reverse proxy on
    this machine (Caddy/nginx), use the address the proxy appended to
    X-Forwarded-For; otherwise the header could be forged by the client.
    """
    remote = request.META.get('REMOTE_ADDR', '')
    if remote in LOCAL_PROXIES:
        forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
        if forwarded:
            return forwarded.split(',')[-1].strip()
    return remote


def _key(scope, value):
    digest = hashlib.sha256(str(value).lower().encode('utf-8')).hexdigest()[:32]
    return 'throttle:%s:%s' % (scope, digest)


def is_limited(scope, value, limit):
    """True when `value` has already used up `limit` hits in `scope`."""
    return (cache.get(_key(scope, value)) or 0) >= limit


def hit(scope, value, window):
    """Record one hit for `value`; the count resets `window` seconds after the first."""
    key = _key(scope, value)
    if cache.add(key, 1, window):
        return
    try:
        cache.incr(key)
    except ValueError:
        # the key expired between add() and incr()
        cache.set(key, 1, window)


def clear(scope, value):
    cache.delete(_key(scope, value))
