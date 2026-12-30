from django.urls import path

from . import views

urlpatterns = [
    path('photo-search/', views.photo_search, name='photo-search'),
    path('matches/<int:pk>/', views.review_match, name='match-review'),
]
