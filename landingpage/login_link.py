"""
"Email me a login link": sends a one-time link that logs you in without a
password, to the same address the password reset form would use.

The link is a signed token like a password reset token, but with its own salt
(so the two can't be swapped) and a short lifetime. It stops working as soon
as it's used, because logging in changes last_login, which is part of the
signature. Opening the link only shows a "Log in" button; the login happens on
the POST, so mail scanners that fetch links in advance can't use it up or end
up logged in.
"""
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.models import User
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core.mail import EmailMessage
from django.http import HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.encoding import force_bytes, force_str
from django.utils.http import base36_to_int, urlsafe_base64_decode, urlsafe_base64_encode
from django.views.decorators.http import require_http_methods

from main import throttle
from profile.models import Profile

LINK_TIMEOUT = 30 * 60

# 5 requests per IP and 3 per account each hour, like password reset.
WINDOW = 60 * 60
LIMIT_IP = 5
LIMIT_ACCOUNT = 3

SENT = ("If an account uses that address or username, a login link has been "
        "emailed to it. The link works once, for 30 minutes.")
BACKEND = 'django.contrib.auth.backends.ModelBackend'


class LoginLinkTokenGenerator(PasswordResetTokenGenerator):
    key_salt = 'flightloggin.landingpage.login_link'

    def check_token(self, user, token):
        if not super().check_token(user, token):
            return False
        try:
            ts = base36_to_int(token.split('-')[0])
        except ValueError:
            return False
        return self._num_seconds(self._now()) - ts <= LINK_TIMEOUT


token_generator = LoginLinkTokenGenerator()


def account_email(user):
    """Where account emails go: the user's email, else their backup email."""
    if user.email:
        return user.email
    profile = Profile.objects.filter(user=user).first()
    return getattr(profile, 'backup_email', '') or ''


def find_accounts(data):
    """Active accounts named by an email address or a username."""
    if '@' in data:
        users = User.objects.filter(email__iexact=data)
    else:
        users = User.objects.filter(username=data)
    return list(users.filter(is_active=True).exclude(pk=settings.DEMO_USER_ID)
                .order_by('username'))


def link_for(request, user):
    return request.build_absolute_uri(reverse('login_link', kwargs={
        'uidb64': urlsafe_base64_encode(force_bytes(user.pk)),
        'token': token_generator.make_token(user),
    }))


def send_login_links(request, email, users):
    """One email to `email` with a link for each of `users`."""
    if len(users) == 1:
        body = ("To log in to your FlightLoggin' account \"{username}\", open "
                "this link:\n{url}\n\n").format(username=users[0].username,
                                                url=link_for(request, users[0]))
    else:
        body = "These FlightLoggin' accounts use this address. Open the link for the one you want:\n\n"
        for user in users:
            body += "{username}:\n{url}\n\n".format(username=user.username,
                                                    url=link_for(request, user))
    body += ("The link works once, within 30 minutes. If you didn't ask for "
             "this, you can ignore this email; nobody can log in without it.\n")
    EmailMessage("Your FlightLoggin' login link", body, to=(email,),
                 from_email='info@flightlogg.in').send()


@require_http_methods(['POST'])
def email_login_link(request):
    data = request.POST.get('data', '').strip()
    ip = throttle.client_ip(request)

    if data and not throttle.is_limited('link-ip', ip, LIMIT_IP):
        throttle.hit('link-ip', ip, WINDOW)

        by_address = {}
        for user in find_accounts(data):
            if throttle.is_limited('link-account', user.pk, LIMIT_ACCOUNT):
                continue
            email = account_email(user)
            if email:
                throttle.hit('link-account', user.pk, WINDOW)
                by_address.setdefault(email.lower(), (email, []))[1].append(user)

        for email, users in by_address.values():
            send_login_links(request, email, users)

    # Same message whether or not the account exists, so this form can't be
    # used to find out who has an account.
    messages.info(request, SENT)
    return HttpResponseRedirect(reverse('landingpage'))


@require_http_methods(['GET', 'POST'])
def login_link(request, uidb64, token):
    try:
        user = User.objects.get(pk=int(force_str(urlsafe_base64_decode(uidb64))),
                                is_active=True)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        user = None

    valid = user is not None and token_generator.check_token(user, token)
    if valid and request.method == 'POST':
        login(request, user, backend=BACKEND)
        return HttpResponseRedirect(reverse('logbook', args=[user.username]))

    return TemplateResponse(request, 'login_link.html', {
        'valid': valid,
        'account': user if valid else None,
    })
