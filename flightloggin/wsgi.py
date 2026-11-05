"""
WSGI entry point, used by gunicorn: `gunicorn flightloggin.wsgi:application`.
"""
import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "flightloggin.settings")

from django.core.wsgi import get_wsgi_application  # noqa: E402

application = get_wsgi_application()
