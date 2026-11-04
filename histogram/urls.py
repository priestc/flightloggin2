from django.urls import re_path

from . import views

urlpatterns = [
    re_path(r'^model-(?P<model>.+)\.png$', views.model, name="histogram-model"),
    re_path(r'^type-(?P<type_>.+)\.png$', views.type_, name="histogram-type"),
    re_path(r'^user_totals.png$', views.user_totals, name="histogram-user_totals"),
]
