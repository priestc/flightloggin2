"""
Django settings for FlightLoggin'.

Everything that differs between machines (secrets, database, debug) comes
from environment variables. For local development, values can instead be
put in flightloggin/settings_local.py (gitignored), which is imported last.
"""
import os

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def env(name, default=None):
    return os.environ.get(name, default)


def env_bool(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ('1', 'true', 'yes', 'on')


DEBUG = env_bool('DJANGO_DEBUG', False)

SECRET_KEY = env('DJANGO_SECRET_KEY', 'insecure-dev-key-only' if DEBUG else None)

ALLOWED_HOSTS = [
    h.strip() for h in
    env('DJANGO_ALLOWED_HOSTS', 'flightlogg.in,www.flightlogg.in,localhost,127.0.0.1').split(',')
    if h.strip()
]
CSRF_TRUSTED_ORIGINS = [
    o.strip() for o in
    env('DJANGO_CSRF_TRUSTED_ORIGINS', 'https://flightlogg.in,https://www.flightlogg.in').split(',')
    if o.strip()
]

ADMINS = [('Chris', 'nbvfour@gmail.com')]
MANAGERS = ADMINS

TIME_ZONE = 'America/Chicago'
LANGUAGE_CODE = 'en-us'
SITE_ID = 1
USE_I18N = False
USE_TZ = True

# Existing tables use 32-bit integer primary keys.
DEFAULT_AUTO_FIELD = 'django.db.models.AutoField'

# The existing schema uses ForeignKey(unique=True) and null=True on an M2M;
# changing them would alter the tables, so silence those warnings.
SILENCED_SYSTEM_CHECKS = ['fields.W340', 'fields.W342']

###############################################################################
# Database

DATABASES = {
    'default': {
        'ENGINE': 'django.contrib.gis.db.backends.postgis',
        'NAME': env('DB_NAME', 'logbook'),
        'USER': env('DB_USER', ''),
        'PASSWORD': env('DB_PASSWORD', ''),
        'HOST': env('DB_HOST', ''),
        'PORT': env('DB_PORT', ''),
        'CONN_MAX_AGE': 60,
        # reconnect instead of erroring when a kept-alive connection was
        # dropped (e.g. deploy/migrate.sh ending sessions during a move)
        'CONN_HEALTH_CHECKS': True,
    }
}

# Cancel any single query that runs longer than this (web server only; set in
# the systemd unit so cron jobs and management commands aren't limited).
if env('DB_STATEMENT_TIMEOUT_MS'):
    DATABASES['default'].setdefault('OPTIONS', {})['options'] = \
        '-c statement_timeout=%d' % int(env('DB_STATEMENT_TIMEOUT_MS'))

if env('GDAL_LIBRARY_PATH'):
    GDAL_LIBRARY_PATH = env('GDAL_LIBRARY_PATH')
if env('GEOS_LIBRARY_PATH'):
    GEOS_LIBRARY_PATH = env('GEOS_LIBRARY_PATH')

###############################################################################
# Static and media files

STATIC_URL = '/static/'
STATIC_ROOT = env('STATIC_ROOT', os.path.join(PROJECT_ROOT, 'static'))
STATICFILES_DIRS = [os.path.join(PROJECT_ROOT, 'static_external')]

MEDIA_URL = '/media/'
MEDIA_ROOT = env('MEDIA_ROOT', os.path.join(PROJECT_ROOT, 'media'))

STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {
        'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage',
    },
}

###############################################################################
# Applications

INSTALLED_APPS = [
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.sites',
    'django.contrib.messages',
    'whitenoise.runserver_nostatic',
    'django.contrib.staticfiles',
    'django.contrib.admin',
    'django.contrib.humanize',
    'django.contrib.gis',
    'django.contrib.sitemaps',

    'logbook',
    'records',
    'plane',
    'airport',
    'main',
    'profile',
    'route',
    'site_stats',
    'realtime',
    'backup',
    'maps',
    'graphs',
    'currency',
    'auto8710',
    'sigs',
    'milestones',
    'manage',
    'style',
    'landingpage',
    'badges',
    'forum',

    'dj_pagination',
    'django_gravatar',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'main.read_only.ReadOnlyMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'dj_pagination.middleware.PaginationMiddleware',
    'share.middleware.share.ShareMiddleware',
    'main.load_shed.LoadShedMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'flightloggin.urls'
WSGI_APPLICATION = 'flightloggin.wsgi.application'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [os.path.join(PROJECT_ROOT, 'static_internal', 'templates')],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.contrib.auth.context_processors.auth',
                'django.template.context_processors.static',
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.template.context_processors.media',
                'django.contrib.messages.context_processors.messages',
                'main.context_processors.user_label',
                'main.context_processors.style_and_ads',
                'main.context_processors.old_browser',
                'main.context_processors.figure_navbar',
                'main.context_processors.site_url',
                'badges.context_processors.badge_count',
                'main.read_only.read_only_banner',
            ],
            'builtins': ['django.templatetags.static'],
        },
    },
]

###############################################################################
# Auth

AUTHENTICATION_BACKENDS = ['django.contrib.auth.backends.ModelBackend']
LOGIN_URL = '/'
LOGIN_REDIRECT_URL = '/logbook'

# "Log in with Google" (landingpage/google_login.py); the button is hidden
# unless both are set. Authorized redirect URIs on the Google OAuth client:
# https://flightlogg.in/login/google/callback/ (and the www. one)
GOOGLE_OAUTH_CLIENT_ID = env('GOOGLE_OAUTH_CLIENT_ID', '')
GOOGLE_OAUTH_CLIENT_SECRET = env('GOOGLE_OAUTH_CLIENT_SECRET', '')

# Google AdSense publisher id ("ca-pub-..."). Auto ads are shown to visitors
# who aren't logged in, and /ads.txt is served from it. Empty turns ads off.
ADSENSE_CLIENT = env('ADSENSE_CLIENT', 'ca-pub-7210120729072266')

###############################################################################
# Cache

CACHES = {
    'default': {
        # Django's file cache, but it checks its size once a minute, not on
        # every write (see main/cache.py)
        'BACKEND': 'main.cache.ThrottledCullFileCache',
        'LOCATION': env('CACHE_DIR', '/tmp/flightloggin-cache'),
        'OPTIONS': {
            # Django's default of 300 entries is far too few: the site has
            # thousands of tailnumber/type/model/airport pages, each with
            # several cached values, so entries were thrown out at random
            # long before their week was up. Entries average ~5 KB.
            'MAX_ENTRIES': 50000,
            # when full, drop a tenth rather than a third
            'CULL_FREQUENCY': 10,
        },
    }
}

###############################################################################
# Email

EMAIL_HOST = env('EMAIL_HOST', 'email-smtp.us-east-1.amazonaws.com')
EMAIL_PORT = int(env('EMAIL_PORT', '587'))
EMAIL_HOST_USER = env('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = env('EMAIL_HOST_PASSWORD', '')
EMAIL_USE_TLS = True
DEFAULT_FROM_EMAIL = 'info@flightlogg.in'
SERVER_EMAIL = DEFAULT_FROM_EMAIL

###############################################################################
# Logging / error reporting

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'verbose': {'format': '%(levelname)s %(asctime)s %(module)s %(message)s'},
    },
    'handlers': {
        'console': {'class': 'logging.StreamHandler', 'formatter': 'verbose'},
    },
    'root': {'level': 'INFO', 'handlers': ['console']},
}

SENTRY_DSN = env('SENTRY_DSN')
if SENTRY_DSN:
    import sentry_sdk
    sentry_sdk.init(dsn=SENTRY_DSN)

###############################################################################
# FlightLoggin' settings

REGEX_USERNAME = r"[\w\d.]{3,30}"

DEMO_USER_ID = int(env('DEMO_USER_ID', '2'))
UNKNOWN_PLANE_ID = int(env('UNKNOWN_PLANE_ID', '90'))
COMMON_USER_ID = int(env('COMMON_USER_ID', '1'))

# the url title where the states will show up, eg: /states/<user>
STATES_URL = 'states'
UPLOADS_DIR = env('UPLOADS_DIR', '/tmp/fl-uploads')
# while this file exists the site refuses writes (see main/read_only.py)
READ_ONLY_FLAG = env('READ_ONLY_FLAG', '/etc/flightloggin/read-only')

BASE_MAP_PATH = env('BASE_MAP_PATH', os.path.join(PROJECT_ROOT, 'media', 'states'))
BADGES_ENABLE = True

GOOGLE_ANALYTICS_CODE = env('GOOGLE_ANALYTICS_CODE', '')
GOOGLE_MAPS_KEY = env('GOOGLE_MAPS_KEY', '')
MIXPANEL_TOKEN = env('MIXPANEL_TOKEN', '')

if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(env('SECURE_HSTS_SECONDS', str(60 * 60 * 24 * 30)))

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
     'OPTIONS': {'min_length': 8}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# Password reset links expire after three days.
PASSWORD_RESET_TIMEOUT = 60 * 60 * 24 * 3

###############################################################################
# Local overrides (development only; gitignored)

try:
    from .settings_local import *  # noqa: F401,F403
except ImportError:
    pass

if 'django_extensions' not in INSTALLED_APPS and DEBUG:
    try:
        import django_extensions  # noqa: F401
        INSTALLED_APPS.append('django_extensions')
    except ImportError:
        pass
