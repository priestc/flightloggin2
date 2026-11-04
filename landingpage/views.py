import json
import random
import string

from django.template.response import TemplateResponse
from django.conf import settings
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.contrib.auth.models import User
from django.contrib.auth import authenticate, login
from django.contrib import messages
from django.core.mail import EmailMessage
from django.views.decorators.cache import cache_page

from profile.models import Profile
from site_stats.models import StatDB
from .forms import RegistrationForm

def landingpage(request):

    stats = StatDB.objects.latest()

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

def registration(request):
    """
    Handle the data coming in from the register form on the landingpage
    """
    if request.POST['signed_request']:
        return fb_registration_callback(request)
    
    register_form = RegisterForm(request.POST)
    if register_form.is_valid():
        user = register_form.save()

    return HttpResponseRedirect('/%s' % user.username)

def reset_password(request):
    if request.POST:
        data = request.POST['data']
        if "@" in data:
            o = {'email': data}
        else:
            o = {'username': data}

        users = User.objects.filter(**o)
        if not users.exists():
            messages.error(request, 'No reset email sent: Email or username does not exist')
        else:
            for u in users:
                try:
                    send_reset_email(u)
                except Exception:
                    messages.error(request, 'No email attached to account %' % data)
                messages.info(request, 'Email sent to %s for user %s' % (u.email, u.username))

    return HttpResponseRedirect(reverse('landingpage'))

def new_login(request):
    """
    Handle data coming in from the login box on the landingpage
    """
    username = request.POST.get('login_username')
    password = request.POST.get('login_password')

    if not request.POST or not (username and password):
        return HttpResponseRedirect(reverse('landingpage'))
    
    user = authenticate(username=username, password=password)
    if user is None:
        messages.error(request, 'Username/password incorrect')
        return HttpResponseRedirect(reverse('landingpage'))

    login(request, user)
    return HttpResponseRedirect(reverse('logbook', args=[request.user.username]))

def send_reset_email(user):
    char_set = string.ascii_uppercase + string.digits
    password = ''.join(random.sample(char_set,10))
    user.set_password(password)
    user.save()

    title = "FlightLoggin' password reset"
    message = """You requested a password reset.\n
    Password: {0}\nUsername: {1}\n
    http://flightlogg.in"""

    message = message.format(password, user.username)

    email = user.email or user.get_profile().backup_email

    if not email:
        raise Exception('No email')

    message = EmailMessage(
        title,
        message,
        to=(email,),
        from_email='info@flightlogg.in',
    )
    message.send()
