from django.urls import path

from . import views

urlpatterns = [
    path('notifications/', views.notification_list, name='notifications'),
    path('notifications/read/', views.read_all, name='notifications-read'),
    path('notifications/settings/', views.notification_settings, name='notification-settings'),
    path('notifications/telegram/', views.connect_telegram, name='telegram-connect'),
    path('notifications/telegram/off/', views.disconnect_telegram, name='telegram-disconnect'),
    path('notifications/push/', views.push_subscribe, name='push-subscribe'),
    path('notifications/<int:pk>/', views.open_notification, name='notification-open'),
    path('sw.js', views.service_worker, name='service-worker'),
]
