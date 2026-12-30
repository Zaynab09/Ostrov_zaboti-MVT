from django.db import models
from django.db.models import Q


class PhotoVector(models.Model):
    """Числовое описание фотографии. По нему сравниваем питомцев, саму фотографию оно не заменяет."""

    notice = models.OneToOneField('animals.LostFound', null=True, on_delete=models.CASCADE, related_name='vector')
    animal = models.OneToOneField('animals.Animal', null=True, on_delete=models.CASCADE, related_name='vector')
    photo = models.CharField(max_length=255)
    data = models.BinaryField()

    class Meta:
        constraints = [models.CheckConstraint(name='vector_has_one_source', condition=(
            Q(notice__isnull=False, animal__isnull=True) | Q(notice__isnull=True, animal__isnull=False)))]


class Match(models.Model):
    """Возможное совпадение объявлений «потерян» и «найден». Решает всегда человек."""

    class Status(models.TextChoices):
        NEW = 'new', 'Проверьте'
        CONFIRMED = 'confirmed', 'Это он'
        DISMISSED = 'dismissed', 'Не он'

    lost = models.ForeignKey('animals.LostFound', on_delete=models.CASCADE, related_name='matches_as_lost')
    found = models.ForeignKey('animals.LostFound', on_delete=models.CASCADE, related_name='matches_as_found')
    score = models.FloatField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.NEW)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-score']
        constraints = [models.UniqueConstraint(fields=['lost', 'found'], name='unique_photo_match')]
