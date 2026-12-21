from django.urls import path

from . import views

app_name = 'forum'

urlpatterns = [
    path('', views.index, name='index'),
    path('f/<int:pk>/', views.forum, name='forum'),
    path('f/<int:pk>/new/', views.new_topic, name='new_topic'),
    path('t/<int:pk>/', views.topic, name='topic'),
    path('t/<int:pk>/reply/', views.reply, name='reply'),
    path('t/<int:pk>/moderate/', views.moderate, name='moderate'),
    path('p/<int:pk>/', views.post_redirect, name='post'),
    path('p/<int:pk>/edit/', views.edit_post, name='edit_post'),
    path('p/<int:pk>/delete/', views.delete_post, name='delete_post'),
]
