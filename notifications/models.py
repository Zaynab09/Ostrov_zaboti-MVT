from django.conf import settings
from django.db import models


class Category(models.TextChoices):
    HEALTH = 'health', 'Прививки и приёмы'
    NOTICES = 'notices', 'Объявления поблизости'
    MATCHES = 'matches', 'Похожие фотографии'
    APPLICATIONS = 'applications', 'Заявки'
    ORDERS = 'orders', 'Заказы'
    FUNDS = 'funds', 'Сборы и платежи'
    TASKS = 'tasks', 'Задания волонтёров'
    MESSAGES = 'messages', 'Личные сообщения'
    AFTERCARE = 'aftercare', 'Питомец в новом доме'


class Notification(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notifications')
    category = models.CharField(max_length=16, choices=Category.choices)
    title = models.CharField(max_length=160)
    text = models.TextField(blank=True)
    url = models.CharField(max_length=255, blank=True)
    # По ключу видно, что такое напоминание уже отправляли.
    key = models.CharField(max_length=120, null=True, blank=True)
    in_digest = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at', '-pk']
        indexes = [models.Index(fields=['user', 'read_at'])]
        constraints = [models.UniqueConstraint(fields=['user', 'key'], name='unique_notification_key')]


class NotificationSettings(models.Model):
    class Frequency(models.TextChoices):
        INSTANT = 'instant', 'Сразу'
        DAILY = 'daily', 'Одним письмом раз в день'

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notification_settings')
    by_email = models.BooleanField(default=True)
    by_telegram = models.BooleanField(default=True)
    by_push = models.BooleanField(default=True)
    frequency = models.CharField(max_length=8, choices=Frequency.choices, default=Frequency.INSTANT)
    muted = models.JSONField(default=list, blank=True)
    telegram_chat = models.CharField(max_length=32, blank=True)
    telegram_code = models.CharField(max_length=40, blank=True, db_index=True)


class PushSubscription(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='push_subscriptions')
    endpoint = models.URLField(max_length=600, unique=True)
    p256dh = models.CharField(max_length=200)
    auth = models.CharField(max_length=100)
