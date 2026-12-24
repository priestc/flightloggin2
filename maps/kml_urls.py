from django.urls import re_path

from plane.models import Plane

from . import kml_views as v
from .utils import plain_kml_option


urlpatterns = [
    re_path(r'tailnumber-(?P<tn>%s+)\.kmz$' % Plane.plane_regex, plain_kml_option(v.routes_tailnumber_kml), name="routes_for_tailnumber-kml"),
    re_path(r'type-(?P<ty>%s+)\.kmz$' % Plane.plane_regex, plain_kml_option(v.routes_type_kml), name="routes_for_type-kml"),
    re_path(r'model-(?P<model>.+)\.kmz$', plain_kml_option(v.routes_model_kml), name="routes_for_model-kml"),
    re_path(r'route-(?P<pk>\d+)(?P<f>[fr]?)\.kmz$', plain_kml_option(v.single_route_kml), name="single_route-kml"),
    re_path(r'single_location-(?P<ident>[A-Z0-9]+)\.kmz$', plain_kml_option(v.single_location_kml), name="single_location-kml"),
    re_path(r'(?P<type>(navaid|location|airport))-(?P<ident>[A-Z0-9_-]+)\.kmz$', plain_kml_option(v.routes_location_kml), name="routes_for_location-kml"),
    re_path(r'(?P<username>\w+)\.kmz$', plain_kml_option(v.single_user), name="user-kml"),
]
