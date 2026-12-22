from django.shortcuts import get_object_or_404
from django.http import HttpResponseRedirect, HttpResponseNotAllowed, HttpResponseForbidden
from django.forms.models import modelformset_factory
from django.urls import reverse
from django.views.decorators.cache import cache_page
from django.views.decorators.csrf import ensure_csrf_cookie
from functools import partial as curry

from main.shortcuts import render_to

from share.decorator import no_share
from maps.utils import qs_to_time_kmz
from route.models import Route
from profile.models import Profile, AutoButton
from plane.models import Plane

from .models import Flight, Columns
from .constants import *
from . import forms
from .utils import proper_plane_widget, logbook_url

###############################################################################

def root_logbook(request):
    """
    Find the last page in the user's logbook, then redirect to that page
    """
    
    from django.shortcuts import redirect
    import math
    
    try:
        per_page = request.display_user.get_profile().per_page
    except:
        per_page = 50
    
    if hasattr(request, 'display_user'):
        user = request.display_user
    else:
        user = request.user

    if not user.is_authenticated:
        # /logbook with nobody logged in: there's no logbook to show
        from django.contrib.auth.views import redirect_to_login
        return redirect_to_login(request.get_full_path())

    flights = Flight.objects.user(user).count()
    last_page = int(math.ceil(flights / float(per_page)))
    
    if last_page == 0:
        last_page = 1
    
    url = reverse("logbook-page", kwargs={"page": last_page,
                                          "username": user})
    
    return redirect(url)

###############################################################################

def delete_flight(request, page):
    url = logbook_url(request.display_user, page)
    
    if not request.POST:
        return HttpResponseNotAllowed("method not allowed")
        
    if request.display_user.username != 'ALL':
        flight_id = request.POST['id']
        Flight.objects.filter(pk=flight_id, user=request.display_user).delete()
        
        from backup.models import edit_logbook
        edit_logbook.send(sender=request.display_user, page=page)
    
    return HttpResponseRedirect(url)

###############################################################################

def edit_flight(request, page):
    
    url = logbook_url(request.display_user, page)
        
    if not request.POST:
        return HttpResponseNotAllowed("method not allowed")
    
    profile,c = Profile.objects.get_or_create(user=request.display_user)
    plane_widget = proper_plane_widget(profile)
    
    flight = get_object_or_404(Flight, pk=request.POST['id'], user=request.display_user)

    form = forms.PopupFlightForm(request.POST,
                           plane_widget=plane_widget,
                           user=request.display_user,
                           instance=flight,
                           prefix="new")

    if form.is_valid() and request.display_user.username != 'ALL':
        form.save()
        
        from backup.models import edit_logbook
        edit_logbook.send(sender=request.display_user, page=page)
        
        return HttpResponseRedirect(url)
        
    return logbook(request, form=form, fail="edit")
    
###############################################################################

def new_flight(request, page):
    if not request.POST:
        url = logbook_url(request.display_user, page)
        return HttpResponseRedirect(url)
    
    profile,c = Profile.objects.get_or_create(user=request.display_user)
    plane_widget = proper_plane_widget(profile)

    flight = Flight(user=request.display_user)
    
    form = forms.PopupFlightForm(request.POST,
                           plane_widget=plane_widget,
                           user=request.display_user,
                           instance=flight,
                           prefix="new")
    
    if form.is_valid() and request.display_user.username != 'ALL':
        form.save()
        
        from backup.models import edit_logbook
        edit_logbook.send(sender=request.display_user)
        
        url = logbook_url(request.display_user, page)
        return HttpResponseRedirect(url)

    return logbook(request, form=form, fail="new")
    
###############################################################################

@render_to("logbook.html")
@no_share('logbook')
def logbook(request, page=0, form=None, fail=None):
    """
    Prepare the Logbook page
    """
    if page == "0":
        url = reverse("logbook", kwargs={"username": request.display_user})
        return HttpResponseRedirect(url)
    
    auto_button,c = AutoButton.objects.get_or_create(user=request.display_user)
    cols, c = Columns.objects.get_or_create(user=request.display_user)
    profile,c = Profile.objects.get_or_create(user=request.display_user)
    
    ################## custom filter form ########################
    
    from .custom_filter import make_filter_form
    ## filter form is created dynamically because each user has different planes
    ## so those dropdowns will be different
    FilterForm = make_filter_form(request.display_user)
    ff = FilterForm()
    
    ##############################################################
    
    all_flights = Flight.objects\
                        .user(request.display_user, disable_future=True)\
                        .order_by('date', 'id')
                        
    filtered_flights = all_flights.select_related()
    total_sign = "Overall"
    
    if request.GET:
        ff = FilterForm(request.GET)
        filtered_flights = filtered_flights.custom_logbook_view(ff)
        ## split it to get just the part after the '?', ignore the part before
        get = "?" + request.get_full_path().split("?")[1]
        total_sign = "Filter"
            
    ############## google maps and google earth filter below ################
    
    earth = request.GET.get('earth')
    maps = request.GET.get('maps')
    
    if earth == 'true':
        routes = Route.objects.filter(flight__in=filtered_flights)
        response = qs_to_time_kmz(routes)
        response['Content-Disposition'] = 'attachment; filename=filter.kmz'
        return response
    
    if maps == 'true':
        url = "http://maps.google.com/?q=http://flightlogg.in/%s/logbook.html%s"
        get = get.replace('maps=true', "earth=true").replace('&', '%26')
        return HttpResponseRedirect(url % (request.display_user.username, get))

    
    ############### pagination stuff below ############################
    
    before_block, after_block, page_of_flights = \
                   Flight.make_pagination(filtered_flights, profile, int(page))
    
    #only make the page table if there are more than one pages overall
    do_pagination = page_of_flights.paginator.num_pages > 1
    
    if not form:
        plane_widget = proper_plane_widget(profile)
        form = forms.PopupFlightForm(plane_widget=plane_widget, prefix="new", user=request.display_user)
    else:
        ## set this variable so we know which popup to prepare to enter the
        ## failed form data
        edit_or_new = fail
        
    return locals()

###############################################################################
###############################################################################
###############################################################################
###############################################################################
###############################################################################

@no_share('NEVER')
@render_to("mass_entry.html")     
def mass_entry(request):
    
    profile,c = Profile.objects.get_or_create(user=request.display_user)
    
    NewFlightFormset = modelformset_factory(
        Flight,
        form=forms.FormsetFlightForm,
        extra=profile.per_page,
        formset=forms.MassEntryFormset
    )
    NewFlightFormset.form = staticmethod(curry(forms.FormsetFlightForm, user=request.display_user))
        
    if request.POST.get('submit'):
        post = request.POST.copy()
        for pk in range(0, profile.per_page):
            # if this line has no date...
            if post["form-%s-date" % pk]:
                # add the user 
                post.update({"form-%s-user" % pk: str(request.user.pk)})
            else:
                # blank the user and plane fields
                post.update({"form-%s-user" % pk: '',
                             "form-%s-plane" % pk: ''})
            
        formset = NewFlightFormset(
            post,
            queryset=Flight.objects.none(),
            user=request.display_user
        )
        
        if formset.is_valid():
            for form in formset.forms:
                instance = form.save(commit=False)
                instance.user = request.display_user
                if instance.date:
                    instance.save()
                    
            # send signal
            from backup.models import edit_logbook
            edit_logbook.send(sender=request.display_user)
            
            from django.urls import reverse
            return HttpResponseRedirect(
                reverse('logbook', kwargs={"username": request.display_user.username})
            )
        
    else:
        qs = Flight.objects.none()
        formset = NewFlightFormset(queryset=qs,
                                   user=request.display_user)

    return locals()

@no_share('NEVER')
@render_to("mass_entry.html")     
def mass_edit(request, page=0):

    flights = Flight.objects.filter(user=request.display_user)
    profile,c = Profile.objects.get_or_create(user=request.display_user)
    
    start = (int(page)-1) * int(profile.per_page)
    duration = int(profile.per_page)
    qs = Flight.objects.filter(user=request.display_user)\
                       .order_by('date')[start:start+duration]
    
    NewFlightFormset = modelformset_factory(
        Flight,
        form=forms.FormsetFlightForm,
        formset=forms.MassEntryFormset,
        extra=0,
        can_delete=True
    )
    NewFlightFormset.form = staticmethod(curry(forms.FormsetFlightForm, user=request.display_user))
        
    if request.POST.get('submit'):
        pqs = Plane.objects.user_common(request.display_user)
        
        formset = NewFlightFormset(request.POST,
                                   queryset=qs,
                                   user=request.display_user)
        
        if formset.is_valid():
            formset.save()
            
            ## send signal to mark this user as having
            ## edited their logbook for today
            from backup.models import edit_logbook
            edit_logbook.send(sender=request.display_user, page=page)
            
            return HttpResponseRedirect(
                reverse('logbook-page',
                        kwargs={"username": request.display_user.username,
                                "page": page})
            )
    else:
        pqs = Plane.objects.user_common(request.display_user)
        formset = NewFlightFormset(queryset=qs, user=request.display_user)

    edit = True     # for rendering some text in the template
    return locals()

@ensure_csrf_cookie
@render_to('mobile_new_flight.html')
def mobile_new_flight(request):
    if request.user == request.display_user or request.display_user.username == 'demo':
        return {}
    return HttpResponseForbidden('Please Log in')