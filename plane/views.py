from airport.models import Location
from main.sampling import sample
from main.site_cache import cached

DAY = 24 * 60 * 60
from django.shortcuts import get_object_or_404
import json

from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, HttpResponseRedirect
from django.contrib.auth.models import User
from django.db.models import Sum, Avg, Max
from django.urls import reverse 
from django.views.decorators.cache import cache_page

from main.shortcuts import render_to

from share.decorator import no_share
from logbook.models import Flight
from route.models import Route

from .models import ModelStats, Plane, TypeStats
from .forms import PopupPlaneForm

@no_share('logbook')
@render_to('planes.html')
def planes(request):
    planes = Plane.objects.filter(user=request.display_user).order_by(
        'manufacturer', 'type', 'tailnumber', 'id')
    form = PopupPlaneForm()
    changed = False
    
    if request.POST.get('submit') == "Create New Plane":
        plane = Plane(user=request.display_user)
        form = PopupPlaneForm(request.POST, instance=plane)      
        edit_or_new = "new"
        
        if form.is_valid():
            plane=form.save(commit=False)
            plane.user=request.display_user
            plane.save()
            changed = True
    
    elif request.POST.get('submit') == "Submit Changes":
        plane = get_object_or_404(Plane, pk=request.POST.get("id"), user=request.display_user)
        form = PopupPlaneForm(request.POST, instance=plane)
        edit_or_new = "edit"
        
        if form.is_valid():
            plane=form.save(commit=False)
            plane.user=request.display_user
            plane.save()
            changed = True
            
    elif request.POST.get('submit') == "Delete Plane":
        plane = get_object_or_404(Plane, pk=request.POST.get("id"), user=request.display_user)
        
        if not plane.flight_set.all().count() > 0:
            plane.delete()
            changed = True
            
    if changed:
        from backup.models import edit_logbook
        edit_logbook.send(sender=request.display_user)
    
    return locals()


@no_share('NEVER')
@login_required()
@render_to('mass_planes.html')
def mass_planes(request, page=0):
    from .forms import PlaneFormset
    
    qs = Plane.objects.filter(user=request.display_user)
        
    if request.POST.get('submit'):
        formset = PlaneFormset(request.POST, queryset=qs)
        
        if formset.is_valid():
            formset.save()
            url = reverse('planes', kwargs={"username": request.display_user.username})
            return HttpResponseRedirect(url)
            
            ## send signal so this user is marked as having edited
            ## their logbook for today
            from backup.models import edit_logbook
            edit_logbook.send(sender=request.display_user)
    
    else:
        formset = PlaneFormset(queryset=qs)
    
    return locals()


###############################################################################

@render_to('tailnumber_profile.html')
def tailnumber_profile(request, tn):
    planes = Plane.objects.filter(hidden=False, tailnumber__iexact=tn)
    flights = Flight.objects.filter(plane__tailnumber__iexact=tn, plane__hidden=False)

    types = cached('tn-types', [tn], lambda: list(
        planes.exclude(type="").values_list('type', flat=True).order_by('type').distinct())) or []
    models = cached('tn-models', [tn], lambda: list(
        planes.exclude(model="").values_list('model', flat=True).order_by('model').distinct())) or []
    users = cached('tn-users-s', [tn], lambda: sample(Plane.get_profiles(tailnumber=tn)), timeout=DAY) or []
    t_hours = cached('tn-hours', [tn], lambda: flights.aggregate(s=Sum('total'))['s'])
    t_flights = cached('tn-flights', [tn], flights.count)

    return locals()

@render_to('type_profile.html')
def type_profile(request, ty):
    flights = Flight.objects.filter(plane__type__iexact=ty)

    ## the users who have flown this type
    users = cached('type-users-s', [ty], lambda: sample(Plane.get_profiles(type=ty)), timeout=DAY) or []
    t_flights = cached('type-flights', [ty], flights.count)
    # Total hours and unique airports read every flight of the type, so
    # `manage.py calc_type_stats` works them out nightly. A type that has
    # appeared since (so has few flights) is worked out here instead.
    stats = TypeStats.objects.filter(type_upper=ty.upper()).first()
    if stats:
        t_hours, u_airports = stats.hours, stats.airports
    else:
        t_hours = cached('type-hours', [ty], lambda: flights.aggregate(s=Sum('total'))['s'])
        u_airports = cached('type-airports', [ty], lambda: Location.objects
                            .filter(routebase__route__flight__plane__type__iexact=ty,
                                    loc_class__lte=2)
                            .values('id').distinct().count())
    tailnumbers = cached('type-tails-s', [ty], lambda: sample(
        Plane.objects.filter(type__iexact=ty).values_list('tailnumber', flat=True)
                     .order_by('tailnumber').distinct())) or []

    return locals()

@render_to('model_profile.html')
def model_profile(request, model):
    
    url_model = model
    model = model.replace('_', ' ')
    flights = Flight.objects.filter(plane__model__iexact=model)

    ## the users who have flown this model
    users = cached('model-users-s', [model], lambda: sample(Plane.get_profiles(model=model)), timeout=DAY) or []
    # worked out nightly like the type pages' (see type_profile)
    stats = ModelStats.objects.filter(model_upper=model.upper()).first()
    if stats:
        t_hours = stats.hours
    else:
        t_hours = cached('model-hours', [model], lambda: flights.aggregate(s=Sum('total'))['s'])
    t_flights = cached('model-flights', [model], flights.count)
    tailnumbers = cached('model-tails-s', [model], lambda: sample(
        Plane.objects.filter(model__iexact=model).values_list('tailnumber', flat=True)
                     .order_by('tailnumber').distinct())) or []

    return locals()

@render_to('search_tailnumbers.html')
def search_tailnumbers(request):

    if not request.GET:
        return locals()
    
    from django.db.models import Q
    
    s = request.GET.get('q')
    
    results = Plane.objects\
                   .filter(tailnumber__icontains=s)\
                   .values('manufacturer', 'tailnumber', 'type', 'model')\
                   .distinct()\
                   .order_by('tailnumber')
    
    count = results.count()
    did_something = True
    
    return locals()

@no_share('logbook')
def user_planes(request):
    from currency.FAA import FAA_Landing, FAA_Medical, FAA_Instrument, FAA_Certs

    user = request.display_user
    planes = Plane.objects.user(user)\
                          .exclude(retired=True)\
                          .select_related()\
                          .annotate(fd=Max('flight__date'))\
                          .order_by('-fd')
    ret = []
    currencies = {}
    for plane in planes:
        if not plane.is_type_rating():
            if plane.cat_class not in currencies:
                # plane is C-152 and SEL has not yet been determined
                currency = plane.currencies()
                currencies[plane.cat_class] = currency
            else:
                # plane is C-152 and SEL has already been calculated
                currency = currencies[plane.cat_class]

        else:
            if plane.type not in currencies:
                # a jet, calculate and then store.
                currency = plane.currencies()
                currencies[plane.type] = currency
            else:
                # already been calculated, use cached value
                currency = currencies[plane.type]

        p = {
            'tailnumber': plane.tailnumber,
            'type': plane.type,
            'id': plane.id,
            'currency': currency,
        }
        ret.append(p)

    return HttpResponse(json.dumps(ret), content_type="application/json")





















