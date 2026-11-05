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
from airport.models import Location
from route.models import Route

from .models import Plane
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
    
    types = Plane.objects\
                 .filter(hidden=False)\
                 .filter(tailnumber__iexact=tn)\
                 .values_list('type', flat=True)\
                 .exclude(type="")\
                 .order_by()\
                 .distinct()
                 
    models = Plane.objects\
                 .filter(hidden=False)\
                 .filter(tailnumber__iexact=tn)\
                 .values_list('model', flat=True)\
                 .exclude(model="")\
                 .order_by()\
                 .distinct()
    
    users = Plane.get_profiles(tailnumber=tn)
    
    t = Flight.objects\
              .filter(plane__tailnumber__iexact=tn)\
              .filter(plane__hidden=False)\
                    
    t_hours = t.aggregate(s=Sum('total'))['s']             
    t_flights = t.count()
    
    routes = Route.objects.filter(flight__plane__tailnumber=tn,
                                  flight__plane__hidden=False)
    
    return locals()

@render_to('type_profile.html')
def type_profile(request, ty):
    
    ## the users who have flown this type
    users = Plane.get_profiles(type=ty)
    
    t_hours = Flight.objects\
                    .filter(plane__type__iexact=ty)\
                    .aggregate(s=Sum('total'))['s'] 
    
    t_flights = Flight.objects.filter(plane__type__iexact=ty).count()
    
    u_airports = Location.objects\
                         .filter(routebase__route__flight__plane__type__iexact=ty,
                                 loc_class__lte=2)\
                         .order_by()\
                         .distinct()\
                         .count()
    
    tailnumbers = Plane.objects\
                       .values_list('tailnumber', flat=True)\
                       .filter(type__iexact=ty)\
                       .order_by('tailnumber')\
                       .distinct()
    
    return locals()

@render_to('model_profile.html')
def model_profile(request, model):
    
    url_model = model
    model = model.replace('_', ' ')
    
    ## the users who have flown this type
    users = Plane.get_profiles(model=model)
    
    # total hours in model
    t_hours = Flight.objects\
                    .filter(plane__model__iexact=model)\
                    .aggregate(s=Sum('total'))['s'] 
    
    # total flights in model
    t_flights = Flight.objects.filter(plane__model__iexact=model).count()
    
    # unique airports
    u_airports = Location.objects\
                         .filter(routebase__route__flight__plane__model__iexact=model,
                                 loc_class__lte=2)\
                         .order_by()\
                         .distinct()\
                         .count()
    
    # tailnumbers of this model
    tailnumbers = Plane.objects\
                       .values_list('tailnumber', flat=True)\
                       .filter(model__iexact=model)\
                       .order_by('tailnumber')\
                       .distinct()
    
    avg_speed = Flight.objects\
                      .user('ALL')\
                      .filter(plane__model__iexact=model)\
                      .exclude(speed__lte=30)\
                      .exclude(app__gt=1)\
                      .exclude(route__total_line_all__lt=50)\
                      .aggregate(s=Avg('speed'))['s'] 
                      
    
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





















