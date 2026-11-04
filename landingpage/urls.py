from django.urls import re_path

from . import views

urlpatterns = [
    re_path(r'^$', views.landingpage, name="landingpage"),
    re_path(r'new_login$', views.new_login, name='new_login'),
    re_path(r'reset_password$', views.reset_password, name='reset_password'),
]
