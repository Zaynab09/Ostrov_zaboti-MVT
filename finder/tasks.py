from celery import shared_task

from animals.models import Animal, LostFound
from . import service, vision


@shared_task
def index_notice(pk):
    row = LostFound.objects.select_related('author').filter(pk=pk).first()
    if row and vision.is_ready():
        service.compare(row)


@shared_task
def index_animal(pk):
    row = Animal.objects.filter(pk=pk).first()
    if row and vision.is_ready():
        service.remember(row)
