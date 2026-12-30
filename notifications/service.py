"""Единая точка отправки уведомлений.

Любой раздел сайта вызывает notify_user(). Запись сразу видна на сайте, а письмо, Telegram и Push
уходят после сохранения данных с учётом настроек получателя.
"""
from core.utils import notify
from .models import Notification, NotificationSettings
from .tasks import deliver


def settings_for(user):
    return NotificationSettings.objects.get_or_create(user=user)[0]


def notify_user(user, category, title, text='', url='', key=None):
    if user is None or not user.is_active:
        return None
    options = settings_for(user)
    if category in options.muted:
        return None
    values = {'category': category, 'title': title, 'text': text, 'url': url,
              'in_digest': options.frequency == NotificationSettings.Frequency.DAILY}
    if key:
        row, created = Notification.objects.get_or_create(user=user, key=key, defaults=values)
        if not created:
            return None
    else:
        row = Notification.objects.create(user=user, **values)
    if not row.in_digest:
        notify(deliver, row.pk)
    return row


def notify_many(users, *args, **kwargs):
    for user in users:
        notify_user(user, *args, **kwargs)


def site_admins():
    from accounts.models import User
    return User.objects.filter(is_active=True, role=User.Role.ADMIN)
