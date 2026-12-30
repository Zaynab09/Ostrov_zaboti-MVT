from celery import shared_task
from django.urls import reverse


@shared_task(autoretry_for=(OSError,), retry_backoff=True, max_retries=3)
def notify_map_subscribers(pk):
    from .models import LostFound, MapSubscription
    from .geography import distance_km
    from .notices import public_text, district_label
    n = LostFound.objects.filter(pk=pk,is_resolved=False).first()
    if not n or n.public_latitude is None:
        return
    from notifications.models import Category
    from notifications.service import notify_many
    recipients = set()
    for sub in MapSubscription.objects.select_related('user').filter(user__is_active=True).exclude(user_id=n.author_id):
        if distance_km(sub.latitude,sub.longitude,n.public_latitude,n.public_longitude) <= sub.radius_km:
            recipients.add(sub.user)
    notify_many(recipients, Category.NOTICES, 'Новое объявление рядом с вами',
                f"{n.get_post_type_display()} · {district_label(n)} · {public_text(n.title)}", reverse('notice', args=[n.pk]))
