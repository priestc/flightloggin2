from django.contrib.auth import logout
from django.conf import settings
from django.http import Http404, HttpResponse, HttpResponsePermanentRedirect, HttpResponseRedirect
from django.views.decorators.cache import never_cache
from django.urls import reverse

from main.shortcuts import render_to
from .models import NewsItem, HelpItem

def logout_view(request):
    """Log out and go to the front page. (Django 5's LogoutView only accepts POST.)"""
    logout(request)
    return HttpResponseRedirect("/")


@render_to("news.html")
def news(request):
    news = NewsItem.objects.all()[:10]
    if request.user.is_authenticated:
        request.display_user = request.user
    return locals()


@render_to("help.html")
def help(request):
    
    helpitems = HelpItem.objects.order_by('category', 'order', 'id')
    
    return locals()

def not_found(request):
    return HttpResponse('404')

def handler500(request):
    from django.shortcuts import render
    return render(request, '500.html', {'shared': False}, status=500)

@never_cache
def is_alive(request):
    return HttpResponse("OK", content_type="text/plain")

def robots(request):
    # A crawler obeys only its own group, so the named groups repeat the
    # Disallow. Crawl-delay spaces out the AI crawlers, whose bursts were
    # slowing pages for everyone; Googlebot ignores Crawl-delay anyway.
    return HttpResponse("""User-agent: *
Disallow: /kml/

User-agent: ClaudeBot
User-agent: meta-externalagent
Crawl-delay: 2
Disallow: /kml/
""", content_type='text/plain')

def ads_txt(request):
    """ Authorizes Google to sell ads on this site. """
    if not settings.ADSENSE_CLIENT:
        raise Http404
    pub = settings.ADSENSE_CLIENT.replace('ca-', '', 1)
    return HttpResponse("google.com, %s, DIRECT, f08c47fec0942fa0\n" % pub,
                        content_type='text/plain')

def remove_html_redirection(request):
    """
    Dirty hack for dealing with redirecting old urls with the '.html' to the
    new scheme.
    """
    url = request.path

    if 'logbook' in url or 'graphs' in url:
        _, user, page = url.split('/')
        url = "/%s/%s" % (page, user)
    
    url = url.replace('.html', '')
    return HttpResponsePermanentRedirect(url)

def temp_redirect(request, ident):
    """
    Urls for the various profile pages have changed, so instead of all old links
    ending up as 404s, return a 301 redirect. After some time, this redirect can be removed
    """
    for item in ('location', 'navaid', 'airport', 'route', 'tailnumber', 'type', 'model'):
        if item in request.path:
            url = reverse('profile-%s' % item, args=(ident,))
            return HttpResponsePermanentRedirect(url)