from django.urls import path

from . import views

urlpatterns = [
    path('', views.inbox, name='messages'),
    path('start/<str:kind>/<int:pk>/', views.start, name='message-start'),
    path('<int:pk>/', views.conversation, name='conversation'),
    path('block/<int:pk>/', views.block, name='message-block'),
    path('complain/<int:pk>/', views.complain, name='message-complain'),
    path('moderation/', views.moderation, name='moderation'),
    path('moderation/<int:pk>/', views.review, name='complaint-review'),
    path('moderation/bans/<int:pk>/', views.unban, name='message-unban'),
]
