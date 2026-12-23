"""
Keep the site answering while scrapers crawl its heavy pages.

Most public pages (tailnumbers, routes, airports, KML maps, other pilots'
logbooks and graphs) query across many flights, and on the small VM a few of
them at once take every request slot. Scrapers request these with ordinary
browser user agents from many addresses, so they can't be told apart by name.

Instead, visitors who aren't logged in may run only HEAVY_SLOTS heavy pages at
a time in each app process; past that they get an immediate 503 with
Retry-After, which crawlers honour by slowing down. Logged-in users and the
light pages below are never limited.
"""
import threading

from django.conf import settings
from django.http import HttpResponse

LIGHT_PREFIXES = (
    '/static/', '/media/', '/forum/', '/landingpage', '/login', '/logout',
    '/new_login', '/openid/', '/reset', '/change_email',
    '/robots.txt', '/ads.txt', '/sitemap', '/favicon', '/news', '/help',
    '/privacy_policy', '/is_alive', '/admin/',
)

_slots = threading.BoundedSemaphore(getattr(settings, 'HEAVY_SLOTS', 1))


def is_light(path):
    return path == '/' or path.startswith(LIGHT_PREFIXES)


class LoadShedMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated or is_light(request.path):
            return self.get_response(request)
        if not _slots.acquire(timeout=getattr(settings, 'HEAVY_WAIT_SECONDS', 2)):
            response = HttpResponse(
                "FlightLogg.in' is busy right now. Please try again in a minute, "
                "or log in.", status=503, content_type='text/plain')
            response['Retry-After'] = '120'
            # A deliberate 503, not a fault: stop Django logging it as an
            # error, which would email the admins once per turned-away crawl.
            # (Caddy's access log still records it.)
            response._has_been_logged = True
            return response
        try:
            return self.get_response(request)
        finally:
            _slots.release()
