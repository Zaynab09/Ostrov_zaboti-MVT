import json
import secrets

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from core.i18n import tr
from core.utils import post_action
from .channels import is_push_address, push_ready, telegram_ready
from .forms import SettingsForm
from .models import PushSubscription
from .service import settings_for


@login_required
def notification_list(request):
    page = Paginator(request.user.notifications.all(), 20).get_page(request.GET.get('page'))
    return render(request, 'notifications/list.html', {'notifications': page, 'page_obj': page})


@post_action
def open_notification(request, pk):
    """Отметить прочитанным и перейти к событию."""
    row = get_object_or_404(request.user.notifications, pk=pk)
    row.read_at = row.read_at or timezone.now()
    row.save(update_fields=['read_at'])
    return redirect(row.url or 'notifications')


@post_action
def read_all(request):
    request.user.notifications.filter(read_at=None).update(read_at=timezone.now())
    return redirect('notifications')


@login_required
def notification_settings(request):
    row = settings_for(request.user)
    form = SettingsForm(request.POST or None, instance=row)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, tr('Настройки сохранены'))
        return redirect('notification-settings')
    return render(request, 'notifications/settings.html', {
        'form': form, 'options': row, 'telegram_ready': telegram_ready() and settings.TELEGRAM_BOT_NAME,
        'push_key': settings.VAPID_PUBLIC_KEY if push_ready() else '', 'devices': request.user.push_subscriptions.count()})


@post_action
def connect_telegram(request):
    """Одноразовая ссылка на бота: по коду бот узнаёт, чей это аккаунт."""
    if not (telegram_ready() and settings.TELEGRAM_BOT_NAME):
        messages.error(request, tr('Telegram на этом сайте пока не настроен.'))
        return redirect('notification-settings')
    row = settings_for(request.user)
    row.telegram_code = secrets.token_urlsafe(18)
    row.save(update_fields=['telegram_code'])
    return redirect(f'https://t.me/{settings.TELEGRAM_BOT_NAME}?start={row.telegram_code}')


@post_action
def disconnect_telegram(request):
    row = settings_for(request.user)
    row.telegram_chat = ''
    row.save(update_fields=['telegram_chat'])
    messages.success(request, tr('Telegram отключён'))
    return redirect('notification-settings')


@post_action
def push_subscribe(request):
    """Подписку создаёт браузер, а static/js/push.js присылает её сюда."""
    try:
        data = json.loads(request.body)
        endpoint, keys = data['endpoint'], data['keys']
        p256dh, auth = str(keys['p256dh']), str(keys['auth'])
    except (ValueError, KeyError, TypeError):
        return HttpResponseBadRequest()
    if not isinstance(endpoint, str) or len(endpoint) > 600 or len(p256dh) > 200 or len(auth) > 100 or not is_push_address(endpoint):
        return HttpResponseBadRequest()
    PushSubscription.objects.update_or_create(endpoint=endpoint, defaults={'user': request.user, 'p256dh': p256dh, 'auth': auth})
    return JsonResponse({'ok': True})


def service_worker(request):
    """Файл отдаём с корня сайта, иначе браузер не разрешит ему работать на всех страницах."""
    return render(request, 'notifications/sw.js', content_type='application/javascript')
