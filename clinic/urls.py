from django.urls import path

from . import passport, views

urlpatterns = [
    path('clinic/', views.doctors, name='clinic'),
    path('clinic/doctors/me/', views.my_doctor_profile, name='doctor-me'),
    path('clinic/doctors/<int:pk>/', views.doctor, name='doctor'),
    path('clinic/doctors/<int:pk>/edit/', views.edit_doctor, name='doctor-edit'),
    path('clinic/doctors/<int:pk>/schedule/', views.schedule, name='doctor-schedule'),
    path('clinic/doctors/<int:pk>/schedule/<int:day>/delete/', views.remove_schedule, name='schedule-delete'),
    path('clinic/doctors/<int:pk>/book/', views.book, name='book'),
    path('clinic/appointments/', views.appointments, name='appointments'),
    path('clinic/appointments/<int:pk>/cancel/', views.cancel_appointment, name='appointment-cancel'),
    path('clinic/appointments/<int:pk>/update/', views.update_appointment, name='appointment-update'),
    path('clinic/pets/', views.pets, name='pets'),
    path('clinic/pets/add/', views.pet_form, name='pet-add'),
    path('clinic/pets/<int:pk>/', views.pet, name='pet'),
    path('clinic/pets/<int:pk>/edit/', views.pet_form, name='pet-edit'),
    path('clinic/pets/<int:pk>/delete/', views.delete_pet, name='pet-delete'),
    path('clinic/pets/<int:pk>/photo/', views.portrait, name='pet-photo'),
    path('clinic/pets/<int:pk>/vaccinations/add/', views.vaccination_form, name='vaccination-add'),
    path('clinic/pets/<int:pk>/vaccinations/<int:item_id>/', views.vaccination_form, name='vaccination-edit'),
    path('clinic/pets/<int:pk>/vaccinations/<int:item_id>/delete/', views.delete_vaccination, name='vaccination-delete'),
    path('clinic/pets/<int:pk>/records/add/', views.record_form, name='record-add'),
    path('clinic/pets/<int:pk>/records/<int:item_id>/', views.record_form, name='record-edit'),
    path('clinic/pets/<int:pk>/records/<int:item_id>/delete/', views.delete_record, name='record-delete'),
    path('clinic/pets/<int:pk>/records/<int:item_id>/document/', views.document, name='record-document'),
    path('clinic/pets/<int:pk>/weight/add/', views.weight_form, name='weight-add'),
    path('clinic/pets/<int:pk>/weight/<int:item_id>/delete/', views.delete_weight, name='weight-delete'),
    path('clinic/pets/<int:pk>/card.pdf', views.summary, name='pet-summary'),
    path('clinic/pets/<int:pk>/access/add/', views.add_grant, name='grant-add'),
    path('clinic/pets/<int:pk>/access/<int:item_id>/delete/', views.revoke_grant, name='grant-delete'),
    path('clinic/pets/<int:pk>/passport/', passport.passport_settings, name='passport-settings'),
    path('clinic/pets/<int:pk>/qr.<str:extension>', passport.qr, name='passport-qr'),
    # Адрес тот же, что в исходном проекте: напечатанные QR-коды продолжат работать.
    path('p/<uuid:slug>', passport.public_card, name='pet-passport-page'),
    path('p/<uuid:slug>/photo/', passport.public_photo, name='pet-passport-photo'),
]
