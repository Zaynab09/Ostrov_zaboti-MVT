from django.urls import path

from . import views

urlpatterns = [
    path('', views.cabinet, name='crm'),
    path('<int:pk>/', views.overview, name='crm-shelter'),
    path('<int:pk>/card/', views.card, name='crm-card'),
    path('<int:pk>/animals/', views.animals, name='crm-animals'),
    path('<int:pk>/animals/<int:animal_id>/', views.animal, name='crm-animal'),
    path('<int:pk>/documents/<int:item_id>/', views.animal_document, name='crm-document'),
    path('<int:pk>/intakes/', views.intakes, name='crm-intakes'),
    path('<int:pk>/intakes/add/', views.intake_form, name='crm-intake-add'),
    path('<int:pk>/applications/', views.applications, name='crm-applications'),
    path('<int:pk>/supplies/', views.supplies, name='crm-supplies'),
    path('<int:pk>/supplies/add/', views.supply_form, name='crm-supply-add'),
    path('<int:pk>/supplies/<int:item_id>/', views.supply, name='crm-supply'),
    path('<int:pk>/supplies/<int:item_id>/edit/', views.supply_form, name='crm-supply-edit'),
    path('<int:pk>/finance/', views.finance, name='crm-finance'),
    path('<int:pk>/finance/add/', views.finance_form, name='crm-finance-add'),
    path('<int:pk>/finance/<int:item_id>/delete/', views.finance_delete, name='crm-finance-delete'),
    path('<int:pk>/people/', views.people, name='crm-people'),
    path('<int:pk>/people/<int:item_id>/remove/', views.staff_remove, name='crm-staff-remove'),
]
