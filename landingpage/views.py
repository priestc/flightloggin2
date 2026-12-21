from django.template.response import TemplateResponse
from django.conf import settings
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.contrib.auth.models import User
from django.contrib.auth import authenticate, login
from django.contrib import messages
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import EmailMessage
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.views.decorators.cache import cache_page

from profile.models import Profile
from site_stats.models import StatDB
from main import throttle
from .forms import RegistrationForm
from . import google_login

def landingpage(request):

    stats = StatDB.objects.latest()
    google_login_enabled = google_login.enabled()

    if request.user.is_authenticated:
        url = reverse('logbook', args=[request.user.username])
        return HttpResponseRedirect(url)

    if request.POST:
        form = RegistrationForm(request.POST)
        if form.is_valid():
            p = form.register()
            password = form.cleaned_data['password']
            user = authenticate(username=p.user.username, password=password)
            login(request, user)
            url = reverse('logbook', args=[request.user.username])
            return HttpResponseRedirect(url)
    else:
        form = RegistrationForm()
    return TemplateResponse(request, 'landingpage.html', locals())


# Login: lock a username after 10 failures, or an IP after 30, for 15 minutes.
LOGIN_WINDOW = 15 * 60
LOGIN_LIMIT_USER = 10
LOGIN_LIMIT_IP = 30

# Password reset: 5 requests per IP and 3 per account each hour.
RESET_WINDOW = 60 * 60
RESET_LIMIT_IP = 5
RESET_LIMIT_ACCOUNT = 3

RESET_SENT = ("If that account exists and has an email address, a link to "
              "reset the password has been emailed to it.")


def reset_password(request):
    if request.method != 'POST':
        return HttpResponseRedirect(reverse('landingpage'))

    data = request.POST.get('data', '').strip()
    ip = throttle.client_ip(request)

    if data and not throttle.is_limited('reset-ip', ip, RESET_LIMIT_IP):
        throttle.hit('reset-ip', ip, RESET_WINDOW)

        if "@" in data:
            users = User.objects.filter(email__iexact=data)
        else:
            users = User.objects.filter(username=data)

        for user in users:
            if throttle.is_limited('reset-account', user.pk, RESET_LIMIT_ACCOUNT):
                continue
            throttle.hit('reset-account', user.pk, RESET_WINDOW)
            send_reset_email(request, user)

    # Same message whether or not the account exists, so this form can't be
    # used to find out who has an account or what their email address is.
    messages.info(request, RESET_SENT)
    return HttpResponseRedirect(reverse('landingpage'))


def new_login(request):
    """
    Handle data coming in from the login box on the landingpage
    """
    username = request.POST.get('login_username')
    password = request.POST.get('login_password')

    if request.method != 'POST' or not (username and password):
        return HttpResponseRedirect(reverse('landingpage'))

    ip = throttle.client_ip(request)
    if (throttle.is_limited('login-user', username, LOGIN_LIMIT_USER) or
            throttle.is_limited('login-ip', ip, LOGIN_LIMIT_IP)):
        messages.error(request, 'Too many failed logins. Try again in 15 minutes.')
        return HttpResponseRedirect(reverse('landingpage'))

    user = authenticate(request, username=username, password=password)
    if user is None:
        throttle.hit('login-user', username, LOGIN_WINDOW)
        throttle.hit('login-ip', ip, LOGIN_WINDOW)
        messages.error(request, 'Username/password incorrect')
        return HttpResponseRedirect(reverse('landingpage'))

    throttle.clear('login-user', username)
    login(request, user)
    return HttpResponseRedirect(reverse('logbook', args=[request.user.username]))


def send_reset_email(request, user):
    """
    Email the user a one-time link for choosing a new password. The password
    isn't changed until they follow it, and the link stops working once the
    password changes or after PASSWORD_RESET_TIMEOUT.
    """
    email = user.email
    if not email:
        profile = Profile.objects.filter(user=user).first()
        email = getattr(profile, 'backup_email', '')
    if not email:
        return False

    url = request.build_absolute_uri(reverse('password_reset_confirm', kwargs={
        'uidb64': urlsafe_base64_encode(force_bytes(user.pk)),
        'token': default_token_generator.make_token(user),
    }))

    message = (
        "Someone asked to reset the password for the FlightLoggin' account "
        "\"{username}\".\n\n"
        "To choose a new password, open this link:\n{url}\n\n"
        "If you didn't ask for this, you can ignore this email; your password "
        "has not been changed.\n"
    ).format(username=user.username, url=url)

    EmailMessage(
        "FlightLoggin' password reset",
        message,
        to=(email,),
        from_email='info@flightlogg.in',
    ).send()
    return True
