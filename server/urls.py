from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from core import views as core

urlpatterns = [
    path('', core.home, name='home'),
    path('language/', core.set_language, name='set-language'),
    path('admin/', admin.site.urls),
    path('', include('accounts.urls')),
    path('', include('animals.urls')),
    path('', include('clinic.urls')),
    path('', include('market.urls')),
    path('', include('story.urls')),
    path('chat/', include('ai_assistant.urls')),
    path('volunteers/', include('volunteers.urls')),
    path('', include('notifications.urls')),
    path('', include('payments.urls')),
    path('shelter-crm/', include('crm.urls')),
    path('messages/', include('messenger.urls')),
    path('aftercare/', include('aftercare.urls')),
    path('lost-found/', include('finder.urls')),
]

# Аватары, фото питомцев и медицинские документы сюда не входят:
# их отдают представления, которые проверяют права.
if settings.DEBUG:
    for folder in ('product_image', 'animals', 'shelters', 'lost_found', 'stories', 'doctors', 'funds'):
        urlpatterns += static(settings.MEDIA_URL + folder + '/', document_root=settings.MEDIA_ROOT / folder)
