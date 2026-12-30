from celery import shared_task

from . import channels
from .models import Notification, NotificationSettings


def send(user, title, body, url, options):
    link = channels.full_url(url)
    if options.by_telegram and options.telegram_chat and channels.telegram_ready():
        channels.telegram('sendMessage', chat_id=options.telegram_chat, text=f'{title}\n{body}\n{link}'.strip())
    if options.by_push and channels.push_ready():
        channels.send_push(user, title, body[:300], url)
    # Почта последней: если почтовый сервер не ответит, остальные каналы уже сработали.
    if options.by_email:
        channels.send_email(user, title, f'{body}\n\n{link}'.strip())


@shared_task
def deliver(pk):
    """Отправить одно уведомление по каналам, которые выбрал получатель."""
    row = Notification.objects.select_related('user__notification_settings').filter(pk=pk).first()
    if row:
        send(row.user, row.title, row.text, row.url, row.user.notification_settings)


@shared_task
def send_digests():
    """Собрать дневные уведомления в одно письмо."""
    for options in NotificationSettings.objects.select_related('user').filter(user__is_active=True):
        rows = list(options.user.notifications.filter(in_digest=True).order_by('created_at'))
        if not rows:
            continue
        # Сначала снимаем отметку: при сбое почты письмо не придёт дважды.
        Notification.objects.filter(pk__in=[row.pk for row in rows]).update(in_digest=False)
        body = '\n\n'.join(f'• {row.title}\n{row.text}'.strip() for row in rows)
        send(options.user, f'Новости за день: {len(rows)}', body, '/notifications/', options)


@shared_task
def send_reminders():
    from .reminders import run_all
    return run_all()
