"""
WSGI entry point, used by gunicorn: `gunicorn flightloggin.wsgi:application`.
"""
import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "flightloggin.settings")

from django.core.wsgi import get_wsgi_application  # noqa: E402

application = get_wsgi_application()

# Import every view module now (Django otherwise does it on the first request).
# With gunicorn --preload this happens once in the master process, so workers
# start ready and share the memory, instead of the first visitor waiting while
# numpy/matplotlib/reportlab load from disk.
from django.urls import get_resolver  # noqa: E402

get_resolver().url_patterns
