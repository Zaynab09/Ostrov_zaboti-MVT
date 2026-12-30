from django.urls import path

from . import views

urlpatterns = [
    path('', views.tasks, name='volunteers'),
    path('join/', views.become, name='volunteer-join'),
    path('profile/', views.profile, name='volunteer-profile'),
    path('offers/', views.offers, name='volunteer-offers'),
    path('offers/add/', views.offer_form, name='volunteer-offer-add'),
    path('offers/<int:pk>/edit/', views.offer_form, name='volunteer-offer-edit'),
    path('tasks/add/', views.task_form, name='volunteer-task-add'),
    path('tasks/<int:pk>/', views.task, name='volunteer-task'),
    path('tasks/<int:pk>/apply/', views.task_apply, name='volunteer-task-apply'),
    path('tasks/<int:pk>/withdraw/', views.task_withdraw, name='volunteer-task-withdraw'),
    path('tasks/<int:pk>/assign/<int:application_id>/', views.task_assign, name='volunteer-task-assign'),
    path('tasks/<int:pk>/complete/', views.task_complete, name='volunteer-task-complete'),
    path('tasks/<int:pk>/cancel/', views.task_cancel, name='volunteer-task-cancel'),
    path('teams/', views.teams, name='volunteer-teams'),
    path('teams/add/', views.team_form, name='volunteer-team-add'),
    path('teams/<int:pk>/membership/', views.team_membership, name='volunteer-team-membership'),
    path('events/', views.events, name='volunteer-events'),
    path('events/add/', views.event_form, name='volunteer-event-add'),
    path('events/<int:pk>/', views.event, name='volunteer-event'),
    path('events/<int:pk>/join/', views.event_join, name='volunteer-event-join'),
    path('events/<int:pk>/leave/', views.event_leave, name='volunteer-event-leave'),
    path('events/<int:pk>/confirm/<int:participation_id>/', views.event_confirm, name='volunteer-event-confirm'),
    path('events/<int:pk>/cancel/', views.event_cancel, name='volunteer-event-cancel'),
    path('history/', views.history, name='volunteer-history'),
    path('certificates/<uuid:number>.pdf', views.certificate, name='volunteer-certificate'),
]
