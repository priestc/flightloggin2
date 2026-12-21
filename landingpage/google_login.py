"""
"Log in with Google": signs a user in to the FlightLoggin' account whose email
address matches the one on their Google account.

Flow (OAuth 2.0 authorization code with PKCE, OpenID Connect):
  1. google_login        stores a random state, nonce and PKCE verifier in the
                         session and redirects to Google.
  2. google_callback     checks the state, swaps the code for an ID token with
                         a direct HTTPS request to Google, checks the token, and
                         looks up accounts with that email address.
  3. google_choose       when several accounts share the address, lets the
                         user pick one of them.

Only addresses Google has verified are matched. This trusts the email address
on an account exactly as much as the password reset form already does: anyone
who can read that inbox could reset the password anyway.

No account is created for an unknown address; the user is told to register.

Needs GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET (an OAuth client of
type "Web application" in Google Cloud). Without them the button is hidden and
these views send people back to the front page.
"""
import base64
import hashlib
import json
import logging
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.models import User
from django.db.models import F
from django.http import HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from main.read_only import is_read_only

log = logging.getLogger(__name__)

AUTH_URL = 'https://accounts.google.com/o/oauth2/v2/auth'
TOKEN_URL = 'https://oauth2.googleapis.com/token'
ISSUERS = ('https://accounts.google.com', 'accounts.google.com')

PENDING_KEY = 'google_login_pending'   # state, nonce, PKCE verifier
CHOICES_KEY = 'google_login_choices'   # account ids to pick from
CHOICES_TTL = 10 * 60
BACKEND = 'django.contrib.auth.backends.ModelBackend'

FAILED = "Google sign-in didn't work. Please try again, or log in with your username."


def enabled():
    return bool(getattr(settings, 'GOOGLE_OAUTH_CLIENT_ID', '') and
                getattr(settings, 'GOOGLE_OAUTH_CLIENT_SECRET', ''))


def _b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode('ascii')


def _b64url_decode(text):
    return base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))


def _redirect_uri(request):
    return request.build_absolute_uri(reverse('google_login_callback'))


def _fail(request, message=FAILED):
    messages.error(request, message)
    return HttpResponseRedirect(reverse('landingpage'))


def _log_in(request, user):
    request.session.pop(CHOICES_KEY, None)
    login(request, user, backend=BACKEND)
    return HttpResponseRedirect(reverse('logbook', args=[user.username]))


@require_http_methods(['GET'])
def google_login(request):
    if not enabled():
        return HttpResponseRedirect(reverse('landingpage'))
    if is_read_only():
        return _fail(request, "Logging in is paused for a few minutes while the site moves to a new server.")

    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    request.session[PENDING_KEY] = {'state': state, 'nonce': nonce, 'verifier': verifier}

    params = {
        'client_id': settings.GOOGLE_OAUTH_CLIENT_ID,
        'redirect_uri': _redirect_uri(request),
        'response_type': 'code',
        'scope': 'openid email',
        'state': state,
        'nonce': nonce,
        'code_challenge': _b64url(hashlib.sha256(verifier.encode('ascii')).digest()),
        'code_challenge_method': 'S256',
        'prompt': 'select_account',
    }
    return HttpResponseRedirect(AUTH_URL + '?' + urllib.parse.urlencode(params))


def _fetch_id_token(request, code, verifier):
    """Swap the authorization code for Google's ID token claims, or None."""
    body = urllib.parse.urlencode({
        'code': code,
        'client_id': settings.GOOGLE_OAUTH_CLIENT_ID,
        'client_secret': settings.GOOGLE_OAUTH_CLIENT_SECRET,
        'redirect_uri': _redirect_uri(request),
        'grant_type': 'authorization_code',
        'code_verifier': verifier,
    }).encode('ascii')
    req = urllib.request.Request(TOKEN_URL, data=body, headers={
        'Content-Type': 'application/x-www-form-urlencoded',
        'Accept': 'application/json',
    })
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            token = json.load(resp)
        # The token came straight from Google over HTTPS, so its signature
        # doesn't need checking (OpenID Connect Core 3.1.3.7); the claims do.
        payload = token['id_token'].split('.')[1]
        return json.loads(_b64url_decode(payload))
    except urllib.error.HTTPError as e:
        log.warning('google login: token endpoint returned %s: %s', e.code, e.read()[:500])
    except (urllib.error.URLError, OSError, KeyError, IndexError, ValueError) as e:
        log.warning('google login: could not get an ID token: %r', e)
    return None


def _verified_email(claims, nonce):
    """The email address from valid ID token claims, or None."""
    if claims.get('iss') not in ISSUERS:
        return None
    aud = claims.get('aud')
    auds = aud if isinstance(aud, list) else [aud]
    if settings.GOOGLE_OAUTH_CLIENT_ID not in auds:
        return None
    try:
        if float(claims.get('exp', 0)) < time.time():
            return None
    except (TypeError, ValueError):
        return None
    if not secrets.compare_digest(str(claims.get('nonce', '')), nonce):
        return None
    if claims.get('email_verified') not in (True, 'true'):
        return None
    email = (claims.get('email') or '').strip()
    return email or None


def matching_users(email):
    """Active accounts with this email address, most recently used first."""
    return list(
        User.objects.filter(email__iexact=email, is_active=True)
        .exclude(pk=settings.DEMO_USER_ID)
        .order_by(F('last_login').desc(nulls_last=True), '-date_joined')
    )


@require_http_methods(['GET'])
def google_callback(request):
    pending = request.session.pop(PENDING_KEY, None)
    if not enabled():
        return HttpResponseRedirect(reverse('landingpage'))
    if request.GET.get('error'):
        # e.g. the user pressed Cancel on Google's page
        return _fail(request, "Google sign-in was cancelled.")
    if is_read_only():
        return _fail(request, "Logging in is paused for a few minutes while the site moves to a new server.")

    state = request.GET.get('state', '')
    code = request.GET.get('code', '')
    if not pending or not code or not secrets.compare_digest(state, pending['state']):
        return _fail(request)

    claims = _fetch_id_token(request, code, pending['verifier'])
    email = claims and _verified_email(claims, pending['nonce'])
    if not email:
        return _fail(request)

    users = matching_users(email)
    if not users:
        return _fail(request,
                     "No FlightLoggin' account uses the email address %s. Log in "
                     "with your username and password, or register a new account." % email)
    if len(users) == 1:
        return _log_in(request, users[0])

    request.session[CHOICES_KEY] = {
        'email': email,
        'ids': [u.pk for u in users],
        'expires': time.time() + CHOICES_TTL,
    }
    return HttpResponseRedirect(reverse('google_login_choose'))


@require_http_methods(['GET', 'POST'])
def google_choose(request):
    """Several accounts share the Google address: pick which to log in to."""
    choices = request.session.get(CHOICES_KEY)
    if not choices or choices.get('expires', 0) < time.time():
        request.session.pop(CHOICES_KEY, None)
        return HttpResponseRedirect(reverse('landingpage'))

    users = {u.pk: u for u in User.objects.filter(pk__in=choices['ids'], is_active=True)}
    if request.method == 'POST':
        try:
            user = users[int(request.POST.get('user_id', ''))]
        except (KeyError, ValueError):
            return HttpResponseRedirect(reverse('google_login_choose'))
        return _log_in(request, user)

    accounts = [users[pk] for pk in choices['ids'] if pk in users]
    return TemplateResponse(request, 'google_login_choose.html', {
        'email': choices['email'],
        'accounts': accounts,
    })
