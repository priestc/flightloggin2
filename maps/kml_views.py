from django.contrib.humanize.templatetags.humanize import intcomma
from django.http import HttpResponse
from django.views.decorators.cache import cache_page

from logbook.models import Flight
from route.models import RouteBase, Route
from share.decorator import no_share

from .utils import *
from airport.models import Location
from main.load_shed import busy_response
from main.sampling import sample_route_ids
from main.site_cache import cached

@cache_page(60 * 60 * 900)
def single_route_kml(request, pk, f=False):
    """
    Return a KMZ file representing a single route. The route PK is passed in as
    opposed to a string representation of the route.
    
    If f=true, the pk is the
    pk of the flight the route is connected to (for one case in the logbook
    template where the flight pk is only available)
    """
    
    if f == "f":
        kwarg = {"flight__pk": pk}
    else:
        kwarg = {"pk": pk}
    
    # the actual route object
    route = Route.goof(**kwarg)
    
    #get distinct routebases to make icons with
    rbs = route.routebase_set.all()
    
    # convert routebases into locations
    l = Location.objects.filter(routebase__in=rbs).distinct()
    
    # convert back to dict and just the relevent bits
    r = dict(kml_rendered=route.kml_rendered,
             simple_rendered=route.simple_rendered)
    
    # make the folders
    f = RouteFolder(name="Route", qs=[r], style="#red_line")
    a = AirportFolder(name='Points', qs=l)

    return folders_to_kmz_response([f,a], add_icon=True)

@cache_page(60 * 60 * 900)
def single_location_kml(request, ident):
    """
    Return a KMZ file representing a single location. Passed in is the ident.
    (as opposed to the pk). No routes!
    """

    l = Location.goof(identifier=ident, loc_class=1)
                     
    f = AirportFolder(name=ident, qs=[l])

    return folders_to_kmz_response([f], add_icon=True)

#------------------------------------------------------------------------------

def routes_location_kml(request, ident, type):
    """
    Returns a KMZ of the routes flown to the passed location identifier
    (a random sample at busy airports), with a point over the location.
    """

    if type == 'navaid':
        lc = 2
    else:
        lc = 1

    #raises 404 if no location is found
    l = Location.goof(identifier=ident, loc_class=lc)

    def build(ids, doc_title):
        return qs_to_time_kmz(Route.objects.filter(id__in=ids),
                              points=(l.identifier, [l]), doc_title=doc_title)

    return sampled_kmz('%s-kmz' % type, l.identifier, RouteBase.objects.filter(
        location__identifier=ident.upper()).values_list('route_id', flat=True), build)

#------------------------------------------------------------------------------

def sampled_kmz(name, key, route_ids, build):
    """
    A KMZ covering every user's flights in some plane or at some airport.
    Popular ones have hundreds of thousands of flights, so past
    MAP_FLIGHT_LIMIT the map shows a random sample of them (and its name
    says so). Kept for a week.

    route_ids is a values_list('route_id') queryset of the flights or
    airport stops to map; build(ids, doc_title) returns the KMZ response for
    the (sampled) route ids.
    """
    def make():
        ids, total = sample_route_ids(route_ids)
        doc_title = None
        if total > len(ids):
            doc_title = "%s: a random %s of %s flights" % (
                key, intcomma(len(ids)), intcomma(total))
        return build(ids, doc_title).content

    content = cached(name, [key], make)
    if content is None:
        return busy_response()
    return HttpResponse(content, content_type="application/vnd.google-earth.kmz")


def _routes_only(ids, doc_title):
    return qs_to_time_kmz(Route.objects.filter(id__in=ids), doc_title=doc_title)


def routes_model_kml(request, model):
    "Returns a KMZ of the routes flown by the passed aircraft model"

    model = model.replace('_', ' ')
    # iexact, like the model page, so the UPPER(model) index is used
    return sampled_kmz('model-kmz', model, Flight.objects.filter(
        plane__model__iexact=model).values_list('route_id', flat=True), _routes_only)

#------------------------------------------------------------------------------

def routes_type_kml(request, ty):
    "Returns a KMZ of the routes flown by the passed aircraft type"

    return sampled_kmz('type-kmz', ty, Flight.objects.filter(
        plane__type__iexact=ty).values_list('route_id', flat=True), _routes_only)

#------------------------------------------------------------------------------

def routes_tailnumber_kml(request, tn):
    "Returns a KMZ of the routes flown by the passed tailnumber"

    def build(ids, doc_title):
        qs = Route.objects.filter(id__in=ids)
        airports = Location.objects\
                           .filter(routebase__route__in=qs, loc_class=1)\
                           .distinct()
        return qs_to_time_kmz(qs, points=("Airports", airports),
                              doc_title=doc_title)

    return sampled_kmz('tailnumber-kmz', tn, Flight.objects.filter(
        plane__tailnumber__iexact=tn).values_list('route_id', flat=True), build)

@no_share('other')
@cache_page(60 * 5)
def single_user(request):
    """
    Returns a combined KML file with both the routes and airports a single user
    has flown to
    """
        
    qs = Route.objects.user(request.display_user)
    
    points = Location.objects\
                     .filter(routebase__route__in=qs)\
                     .filter(loc_class=1)\
                     .distinct()
    
    return qs_to_time_kmz(qs, points=('Airports', points))
