"""Каналы доставки: почта, Telegram и Web Push."""
import json
import logging
from urllib.parse import urlsplit

import requests
from django.conf import settings
from django.core.mail import EmailMessage

logger = logging.getLogger(__name__)
# Адрес подписки присылает браузер. Отправляем только известным службам, а не на любой адрес.
PUSH_HOSTS = ('fcm.googleapis.com', 'updates.push.services.mozilla.com', '.push.apple.com', '.notify.windows.com')


def full_url(path):
    return settings.SITE_URL.rstrip('/') + path if path else ''


def send_email(user, title, body):
    if user.email and not user.email.endswith('.invalid'):
        EmailMessage(subject=f'{title} — Островок Заботы', body=f'Здравствуйте, {user.username}!\n\n{body}', to=[user.email]).send()


def telegram_ready():
    return bool(settings.TELEGRAM_BOT_TOKEN)


def telegram(method, timeout=10, **data):
    """Вызов Telegram. В журнал не попадает адрес запроса, потому что в нём есть токен бота."""
    try:
        response = requests.post(f'https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/{method}', json=data, timeout=timeout)
        return response.json()
    except (requests.RequestException, ValueError) as error:
        logger.warning('Telegram не ответил: %s', type(error).__name__)
        return {}


def push_ready():
    return bool(settings.VAPID_PUBLIC_KEY and settings.VAPID_PRIVATE_KEY)


def is_push_address(address):
    parts = urlsplit(address)
    host = parts.hostname or ''
    return parts.scheme == 'https' and any(host.endswith(name) if name[0] == '.' else host == name for name in PUSH_HOSTS)


def send_push(user, title, text, url):
    from pywebpush import WebPushException, webpush
    for row in user.push_subscriptions.all():
        try:
            webpush({'endpoint': row.endpoint, 'keys': {'p256dh': row.p256dh, 'auth': row.auth}},
                    json.dumps({'title': title, 'text': text, 'url': url}), vapid_private_key=settings.VAPID_PRIVATE_KEY,
                    vapid_claims={'sub': settings.VAPID_CONTACT}, timeout=10)
        except WebPushException as error:
            if error.response is not None and error.response.status_code in (404, 410):
                row.delete()  # Браузер отменил подписку.
            else:
                logger.warning('Push не отправлен: %s', type(error).__name__)
        except (requests.RequestException, ValueError) as error:
            logger.warning('Push не отправлен: %s', type(error).__name__)
