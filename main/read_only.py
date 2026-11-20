"""
Read-only mode, used while the site moves to a new server.

Touch the file named by settings.READ_ONLY_FLAG (no restart needed) and the
site keeps serving pages but refuses anything that would change data, with a
banner explaining why. deploy/migrate.sh turns this on during the final copy
of the database, and also sets the database itself read-only as a backstop,
so nothing can be written to the old server after its last dump.
"""
import os

from django.conf import settings
from django.http import HttpResponse

SAFE_METHODS = ('GET', 'HEAD', 'OPTIONS')

MESSAGE = ("FlightLogg.in' is moving to a new server. You can view your "
           "logbook, but changes are paused for a few minutes. Please try "
           "again shortly.")


def is_read_only():
    flag = getattr(settings, 'READ_ONLY_FLAG', None)
    return bool(flag) and os.path.exists(flag)


class ReadOnlyMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method not in SAFE_METHODS and is_read_only():
            body = ("<!DOCTYPE html><html><head><title>Back in a few minutes"
                    "</title></head><body style='font-family:sans-serif;"
                    "max-width:40em;margin:4em auto'><h1>Back in a few minutes"
                    "</h1><p>%s</p><p>Nothing was saved. Use your browser's "
                    "back button to keep what you typed.</p></body></html>"
                    % MESSAGE)
            response = HttpResponse(body, status=503)
            response['Retry-After'] = '300'
            return response
        return self.get_response(request)


def read_only_banner(request):
    """Context processor: READ_ONLY_MESSAGE is set while in read-only mode."""
    if is_read_only():
        return {'READ_ONLY_MESSAGE': MESSAGE}
    return {}
