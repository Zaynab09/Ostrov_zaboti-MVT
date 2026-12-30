from django.conf import settings
from django.db import models


class FollowUp(models.Model):
    """Сопровождение питомца после одобренной заявки."""

    application = models.OneToOneField('animals.FosterApplication', on_delete=models.CASCADE, related_name='followup')
    animal = models.ForeignKey('animals.Animal', on_delete=models.CASCADE, related_name='followups')
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='followups')
    started_on = models.DateField()
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['-started_on', '-pk']

    def __str__(self):
        return f'{self.animal} · {self.started_on:%d.%m.%Y}'


class Step(models.Model):
    """Пункт чек-листа: подготовка дома, привыкание, визит к врачу или фотоотчёт."""

    class Kind(models.TextChoices):
        HOME = 'home', 'Подготовка дома'
        ADAPTATION = 'adaptation', 'Привыкание'
        VISIT = 'visit', 'Визиты'
        REPORT = 'report', 'Фотоотчёты'

    followup = models.ForeignKey(FollowUp, on_delete=models.CASCADE, related_name='steps')
    kind = models.CharField(max_length=10, choices=Kind.choices)
    title = models.CharField(max_length=200)
    due_on = models.DateField()
    done_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['due_on', 'pk']


class PhotoReport(models.Model):
    followup = models.ForeignKey(FollowUp, on_delete=models.CASCADE, related_name='reports')
    text = models.TextField(max_length=2000)
    photo = models.ImageField(upload_to='private_aftercare/%Y/%m/', blank=True)
    reply = models.TextField(max_length=2000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


class HelpRequest(models.Model):
    class Kind(models.TextChoices):
        ADVICE = 'advice', 'Нужна консультация'
        HEALTH = 'health', 'Проблема со здоровьем'
        BEHAVIOR = 'behavior', 'Проблема с поведением'
        RETURN = 'return', 'Не могу оставить питомца'

    followup = models.ForeignKey(FollowUp, on_delete=models.CASCADE, related_name='help_requests')
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.ADVICE)
    text = models.TextField(max_length=2000)
    answer = models.TextField(max_length=2000, blank=True)
    answered_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
