from django.conf import settings
from django.urls import re_path

from . import views
from .models import Plane

U = settings.REGEX_USERNAME

urlpatterns = [
    re_path(r'^tailnumber/(?P<tn>%s+)$' % Plane.plane_regex, views.tailnumber_profile, name="profile-tailnumber"),
    re_path(r'^type/(?P<ty>%s+)$' % Plane.plane_regex, views.type_profile, name="profile-type"),
    re_path(r'^model/(?P<model>.+)$', views.model_profile, name="profile-model"),
    re_path(r'^mass/(?P<username>%s)$' % U, views.mass_planes, name="mass-planes"),
    re_path(r'(?P<username>%s)\.json' % U, views.user_planes),
    re_path(r'(?P<username>%s)$' % U, views.planes, name="planes"),
    re_path(r'^search/tailnumbers$', views.search_tailnumbers),
]
