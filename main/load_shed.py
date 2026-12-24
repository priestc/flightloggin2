"""
Keep the site answering while scrapers crawl its heavy pages.

Most public pages (tailnumbers, routes, airports, KML maps, other pilots'
logbooks and graphs) query across many flights, and a few of them at once can
take the whole machine. So visitors who aren't logged in may only run a limited
number of heavy pages at a time; past that they get an immediate 503 with
Retry-After. Logged-in users and the light pages below are never limited.

How many heavy pages may run is not fixed; it follows how fast they finish:

* Shared: every app process uses one count, kept in a small file in /tmp (the
  service's private /tmp, which all its processes share) under a file lock.
  Each running page is recorded with its process id and start time, so a
  process that dies mid-request can't leak a slot.
* Self-adjusting: each finished heavy page reports how long it took. While the
  smoothed time stays under HEAVY_TARGET_SECONDS and the limit is actually
  being reached, the limit grows (by about one per two rounds of pages); when pages
  slow past the target it is cut by a quarter, at most every couple of seconds.
  It stays between HEAVY_MIN and HEAVY_MAX. Changes are logged.
* Crawlers last: browsers that say they are crawlers get at most
  HEAVY_CRAWLER_SHARE of the limit and no waiting (they retry on 503). Other
  visitors may use all of it and wait up to HEAVY_HUMAN_WAIT_SECONDS for room.
"""
import fcntl
import itertools
import json
import logging
import math
import os
import re
import tempfile
import threading
import time
from contextlib import contextmanager

from django.conf import settings
from django.http import HttpResponse

log = logging.getLogger(__name__)

LIGHT_PREFIXES = (
    '/static/', '/media/', '/forum/', '/landingpage', '/login', '/logout',
    '/new_login', '/openid/', '/reset', '/change_email',
    '/robots.txt', '/ads.txt', '/sitemap', '/favicon', '/news', '/help',
    '/privacy_policy', '/is_alive', '/admin/',
)
CRAWLER_RE = re.compile(
    r'bot|crawl|spider|slurp|facebookexternalhit|meta-externalagent|'
    r'python-requests|python-urllib|go-http-client|scrapy|curl|wget|'
    r'httpclient|libwww', re.I)

DEFAULTS = {
    'HEAVY_MIN': 1,                 # never fewer heavy pages at once than this
    'HEAVY_MAX': 3,                 # nor more (the server has one CPU)
    'HEAVY_START': 2,               # limit for a fresh state file
    'HEAVY_TARGET_SECONDS': 1.0,    # a heavy page should finish within this
    # short: a waiting request holds an app thread that light pages need
    'HEAVY_HUMAN_WAIT_SECONDS': 0.25,
    'HEAVY_CRAWLER_SHARE': 0.5,
    'HEAVY_STALE_SECONDS': 70,      # longer than gunicorn's timeout
}
EWMA_WEIGHT = 0.2      # weight of the newest page time in the smoothed time
CUT_FACTOR = 0.75
CUT_EVERY = 2.0        # seconds between cuts, so one burst isn't cut many times
BUSY_WINDOW = 10.0     # grow only if the limit was reached this recently
POLL = 0.05


def conf(name):
    return getattr(settings, name, DEFAULTS[name])


def state_path():
    return getattr(settings, 'HEAVY_STATE_FILE', None) or os.path.join(
        tempfile.gettempdir(), 'flightloggin-load-shed.json')


def is_light(path):
    return path == '/' or path.startswith(LIGHT_PREFIXES)


def is_crawler(request):
    return bool(CRAWLER_RE.search(request.META.get('HTTP_USER_AGENT', '')))


# flock excludes other processes, not other threads of this one
_thread_lock = threading.Lock()
_tokens = itertools.count()


@contextmanager
def shared_state():
    """The shared state, locked against every other thread and process.
    Changes made to it are saved on the way out."""
    with _thread_lock, open(state_path(), 'a+') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        try:
            state = json.loads(f.read())
        except ValueError:
            state = {}
        state.setdefault('limit', float(conf('HEAVY_START')))
        state.setdefault('slots', {})
        before = json.dumps(state, sort_keys=True)
        yield state
        after = json.dumps(state, sort_keys=True)
        if after != before:
            f.seek(0)
            f.truncate()
            f.write(after)
            f.flush()


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


def _reap(state, now):
    stale = conf('HEAVY_STALE_SECONDS')
    for token, (pid, started, _crawler) in list(state['slots'].items()):
        if now - started > stale or not _alive(pid):
            del state['slots'][token]


def room_for(limit, crawler):
    if crawler:
        return max(1, math.floor(limit * conf('HEAVY_CRAWLER_SHARE')))
    return max(1, math.floor(limit))


def try_acquire(crawler):
    """Take a slot if there is room; returns its token, or None."""
    now = time.time()
    with shared_state() as state:
        _reap(state, now)
        room = room_for(state['limit'], crawler)
        running = len(state['slots'])
        if running >= room:
            state['busy_at'] = now
            return None
        if running + 1 >= room:
            state['busy_at'] = now
        token = '%d-%d' % (os.getpid(), next(_tokens))
        state['slots'][token] = [os.getpid(), now, crawler]
        return token


def acquire(crawler, wait):
    deadline = time.monotonic() + wait
    while True:
        token = try_acquire(crawler)
        if token or time.monotonic() >= deadline:
            return token
        time.sleep(POLL)


def release(token, seconds):
    """Free a slot and adjust the limit by how long the page took."""
    now = time.time()
    with shared_state() as state:
        state['slots'].pop(token, None)
        if seconds is None:
            return
        avg = state.get('avg')
        avg = seconds if avg is None else EWMA_WEIGHT * seconds + (1 - EWMA_WEIGHT) * avg
        state['avg'] = round(avg, 3)
        old = state['limit']
        if avg > conf('HEAVY_TARGET_SECONDS'):
            if now - state.get('cut_at', 0) >= CUT_EVERY:
                state['limit'] = max(float(conf('HEAVY_MIN')), old * CUT_FACTOR)
                state['cut_at'] = now
        elif now - state.get('busy_at', 0) < BUSY_WINDOW:
            state['limit'] = min(float(conf('HEAVY_MAX')), old + 0.5 / old)
        state['limit'] = round(state['limit'], 3)
        if math.floor(state['limit']) != math.floor(old):
            log.info("load shed: heavy page limit %d -> %d (pages averaging %.2fs)",
                     math.floor(old), math.floor(state['limit']), avg)


def busy_response():
    response = HttpResponse(
        "FlightLogg.in' is busy right now. Please try again in a minute, "
        "or log in.", status=503, content_type='text/plain')
    response['Retry-After'] = '120'
    # A deliberate 503, not a fault: stop Django logging it as an error,
    # which would email the admins once per turned-away crawl.
    # (Caddy's access log still records it.)
    response._has_been_logged = True
    return response


class LoadShedMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated or is_light(request.path):
            return self.get_response(request)
        crawler = is_crawler(request)
        token = acquire(crawler, 0 if crawler else conf('HEAVY_HUMAN_WAIT_SECONDS'))
        if not token:
            return busy_response()
        started = time.monotonic()
        seconds = None
        try:
            response = self.get_response(request)
            seconds = time.monotonic() - started
            return response
        finally:
            # a page that raised says nothing reliable about speed
            release(token, seconds)
