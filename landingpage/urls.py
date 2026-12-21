from django.contrib.auth import views as auth_views
from django.urls import path, re_path

from . import google_login, login_link, views

urlpatterns = [
    re_path(r'^$', views.landingpage, name="landingpage"),
    re_path(r'^new_login$', views.new_login, name='new_login'),
    path('login/google/', google_login.google_login, name='google_login'),
    path('login/google/callback/', google_login.google_callback, name='google_login_callback'),
    path('login/google/choose/', google_login.google_choose, name='google_login_choose'),
    path('login/email/', login_link.email_login_link, name='email_login_link'),
    path('login/link/<uidb64>/<token>/', login_link.login_link, name='login_link'),
    re_path(r'^reset_password$', views.reset_password, name='reset_password'),
    path('reset/<uidb64>/<token>/',
         auth_views.PasswordResetConfirmView.as_view(
             template_name='password_reset_confirm.html',
             success_url='/reset/done/'),
         name='password_reset_confirm'),
    path('reset/done/',
         auth_views.PasswordResetCompleteView.as_view(
             template_name='password_reset_complete.html'),
         name='password_reset_complete'),
]
