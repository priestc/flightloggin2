"""
Caching for the expensive site-wide numbers on the tailnumber, type, model
and airport pages (total hours, flight counts, user lists...).

These aggregate over every user's flights, which is slow on the VM's disk,
and they barely change, so each value is computed once and kept for a week.
If the database cancels a query for running too long (DB_STATEMENT_TIMEOUT_MS),
the page shows without that number, and the failure is remembered for an
hour so crawlers can't keep re-triggering the same slow query.
"""
import hashlib
import logging

from django.core.cache import cache
from django.db import OperationalError

log = logging.getLogger(__name__)

WEEK = 7 * 24 * 60 * 60
RETRY_AFTER_TIMEOUT = 60 * 60
_MISSING = object()


def _key(name, *parts):
    raw = "|".join(str(p).lower() for p in parts)
    return "site-stat:%s:%s" % (name, hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32])


def cached(name, parts, compute, timeout=WEEK):
    """
    Return compute(), cached under (name, parts). Querysets should be turned
    into lists inside compute() so the results, not the query, get cached.
    Returns None if the query was cancelled for taking too long.
    """
    key = _key(name, *parts)
    value = cache.get(key, _MISSING)
    if value is not _MISSING:
        return value
    try:
        value = compute()
    except OperationalError as e:
        if "statement timeout" not in str(e):
            raise
        log.warning("site stat %s%r timed out", name, tuple(parts))
        cache.set(key, None, RETRY_AFTER_TIMEOUT)
        return None
    cache.set(key, value, timeout)
    return value
