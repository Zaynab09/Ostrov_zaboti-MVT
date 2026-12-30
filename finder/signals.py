from django.db.models.signals import post_save
from django.dispatch import receiver

from animals.models import Animal, LostFound
from core.utils import notify
from .tasks import index_animal, index_notice


@receiver(post_save, sender=LostFound)
def notice_saved(sender, instance, raw, update_fields=None, **kwargs):
    if not raw and update_fields is None:
        notify(index_notice, instance.pk)


@receiver(post_save, sender=Animal)
def animal_saved(sender, instance, raw, update_fields=None, **kwargs):
    if not raw and update_fields is None:
        notify(index_animal, instance.pk)
