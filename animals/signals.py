from django.db.models.signals import post_save
from django.dispatch import receiver

from core.utils import notify
from .models import LostFound
from .tasks import notify_map_subscribers


@receiver(post_save, sender=LostFound)
def new_map_notice(sender, instance, created, raw, **kwargs):
    if created and not raw and not instance.is_resolved and instance.public_latitude is not None:
        notify(notify_map_subscribers, instance.pk)
