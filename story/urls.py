from django.urls import path

from . import views

urlpatterns = [
    path('stories/', views.StoryList.as_view(), name='stories'),
    path('stories/my/', views.my_stories, name='my-stories'),
    path('stories/add/', views.StoryCreate.as_view(), name='story-add'),
    path('stories/<int:pk>/', views.story, name='story'),
    path('stories/<int:pk>/edit/', views.StoryUpdate.as_view(), name='story-edit'),
    path('stories/<int:pk>/delete/', views.StoryDelete.as_view(), name='story-delete'),
    path('stories/<int:pk>/like/', views.like, name='story-like'),
    path('stories/<int:pk>/moderate/', views.moderate, name='story-moderate'),
]
