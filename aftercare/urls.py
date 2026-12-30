from django.urls import path

from . import views

urlpatterns = [
    path('', views.my_followups, name='followups'),
    path('shelter/<int:pk>/', views.shelter_followups, name='aftercare-shelter'),
    path('<int:pk>/', views.followup, name='followup'),
    path('<int:pk>/steps/<int:step_id>/', views.toggle_step, name='followup-step'),
    path('<int:pk>/report/', views.add_report, name='followup-report'),
    path('<int:pk>/report/<int:item_id>/photo/', views.report_photo, name='followup-photo'),
    path('<int:pk>/help/', views.ask_help, name='followup-help'),
    path('<int:pk>/answer/<str:kind>/<int:item_id>/', views.answer, name='followup-answer'),
    path('<int:pk>/finish/', views.finish, name='followup-finish'),
]
