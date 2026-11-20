# -*- coding: utf-8 -*-
"""
Read-only mode for the OLD Python 2 site on DigitalOcean, used only while it
moves to the new server (see deploy/cutover-from-do.sh). Python 2 and 3.

Installed by wrapping the WSGI app at the end of flightloggin/wsgi.py:

    from flightloggin.readonly_mode import ReadOnly
    application = ReadOnly(application)

While FLAG exists, saves (anything but GET/HEAD/OPTIONS) get a 503 page and
HTML pages get a banner. Without the flag it passes everything through. A
request with the header X-FL-Readonly-Test: 1 behaves as if the flag were
set, so the install can be tested without pausing anyone else.
"""
import os

FLAG = os.path.expanduser('~chris/fl-read-only')

MESSAGE = (u"FlightLogg.in' is moving to a new server. You can view your "
           u"logbook, but changes are paused for a few minutes. Please try "
           u"again shortly.")

PAGE = (u"<!DOCTYPE html><html><head><meta charset='utf-8'><title>Back in a "
        u"few minutes</title></head><body style='font-family:sans-serif;"
        u"max-width:40em;margin:4em auto'><h1>Back in a few minutes</h1><p>%s"
        u"</p><p>Nothing was saved. Use your browser's back button to keep "
        u"what you typed.</p></body></html>" % MESSAGE).encode('utf-8')

BANNER = (u'<div style="background:#fff3cd;color:#664d03;border-bottom:1px '
          u'solid #ffda6a;padding:8px;text-align:center">%s</div>'
          % MESSAGE).encode('utf-8')


class ReadOnly(object):
    def __init__(self, app):
        self.app = app

    def __call__(self, environ, start_response):
        paused = (os.path.exists(FLAG)
                  or environ.get('HTTP_X_FL_READONLY_TEST') == '1')
        if not paused:
            return self.app(environ, start_response)

        if environ.get('REQUEST_METHOD', 'GET') not in ('GET', 'HEAD', 'OPTIONS'):
            start_response('503 Service Unavailable', [
                ('Content-Type', 'text/html; charset=utf-8'),
                ('Content-Length', str(len(PAGE))),
                ('Retry-After', '300'),
            ])
            return [PAGE]

        captured = {}

        def capture(status, headers, exc_info=None):
            captured['status'], captured['headers'] = status, headers
            captured['exc_info'] = exc_info
            return lambda data: captured.setdefault('early', []).append(data)

        result = self.app(environ, capture)
        try:
            body = b''.join(captured.get('early', []) + list(result))
        finally:
            if hasattr(result, 'close'):
                result.close()

        headers = captured['headers']
        ctype = dict((k.lower(), v) for k, v in headers).get('content-type', '')
        if 'text/html' in ctype:
            i = body.find(b'<body')
            j = body.find(b'>', i) if i != -1 else -1
            if j != -1:
                body = body[:j + 1] + BANNER + body[j + 1:]
                headers = [(k, v) for k, v in headers if k.lower() != 'content-length']
                headers.append(('Content-Length', str(len(body))))
        start_response(captured['status'], headers, captured['exc_info'])
        return [body]
