from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Exists, OuterRef, Value
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import User
from core.i18n import tr
from core.utils import admin_required, go_back, post_action
from notifications.models import Category
from notifications.service import notify_many, site_admins
from .models import Ban, Block, Complaint, Conversation, Message
from . import service

KINDS = ('notice', 'shelter', 'doctor', 'volunteer', 'support')


@login_required
def inbox(request):
    never = datetime(2000, 1, 1, tzinfo=dt_timezone.utc)
    unread = Message.objects.filter(conversation=OuterRef('conversation'), is_hidden=False,
                                    created_at__gt=Coalesce(OuterRef('seen_at'), Value(never))).exclude(author=request.user)
    rows = request.user.conversations.select_related('conversation').annotate(unread=Exists(unread)).order_by('-conversation__updated_at')
    return render(request, 'messenger/inbox.html', {
        'rows': rows, 'blocks': request.user.blocks.select_related('blocked'),
        'complaints': Complaint.objects.filter(status='new').count() if request.user.role == 'admin' else 0})


@post_action
def start(request, kind, pk):
    if kind not in KINDS:
        return redirect('messages')
    try:
        return redirect('conversation', service.open_conversation(kind, pk, request.user).pk)
    except service.Refused as error:
        messages.error(request, str(error))
        return go_back(request, 'messages')


@login_required
def conversation(request, pk):
    row = get_object_or_404(Conversation, pk=pk, members__user=request.user)
    if request.method == 'POST':
        try:
            service.send_message(row, request.user, request.POST.get('text', ''))
        except service.Refused as error:
            messages.error(request, str(error))
        return redirect('conversation', pk)
    service.mark_seen(row, request.user)
    rows = list(service.visible_messages(row, request.user).order_by('-pk')[:200])[::-1]
    people = [member.user for member in row.members.select_related('user').exclude(user=request.user)]
    blocked = set(request.user.blocks.values_list('blocked_id', flat=True))
    return render(request, 'messenger/conversation.html', {'conversation': row, 'chat': rows, 'people': people, 'blocked': blocked})


@post_action
def block(request, pk):
    """Заблокировать собеседника или снять блокировку."""
    person = get_object_or_404(User.objects.exclude(pk=request.user.pk), pk=pk)
    known = Conversation.objects.filter(members__user=request.user).filter(members__user=person).exists()
    row = Block.objects.filter(user=request.user, blocked=person).first()
    if row:
        row.delete()
        messages.success(request, tr('Блокировка снята'))
    elif known:
        Block.objects.create(user=request.user, blocked=person)
        messages.success(request, tr('Пользователь заблокирован'))
    return redirect('messages')


@post_action
def complain(request, pk):
    row = get_object_or_404(Message.objects.exclude(author=request.user), pk=pk, conversation__members__user=request.user)
    _, created = Complaint.objects.get_or_create(message=row, user=request.user)
    if created:
        notify_many(site_admins(), Category.MESSAGES, 'Новая жалоба на сообщение', row.author.username, reverse('moderation'))
    messages.success(request, tr('Жалоба отправлена администратору'))
    return redirect('conversation', row.conversation_id)


# --- Модерация ---

@admin_required
def moderation(request):
    """Администратор видит только сообщения, на которые пожаловались."""
    return render(request, 'messenger/moderation.html', {
        'complaints': Complaint.objects.select_related('message__author', 'user')[:100],
        'bans': Ban.objects.select_related('user').filter(until__gt=timezone.now())})


@require_POST
@admin_required
def review(request, pk):
    row = get_object_or_404(Complaint.objects.select_related('message__author'), pk=pk)
    action = request.POST.get('action')
    if action in ('hide', 'ban'):
        Message.objects.filter(pk=row.message_id).update(is_hidden=True)
        Complaint.objects.filter(message=row.message).update(status=Complaint.Status.ACCEPTED)
        if action == 'ban':
            Ban.objects.update_or_create(user=row.message.author, defaults={'until': timezone.now() + timedelta(days=7)})
    elif action == 'decline':
        row.status = Complaint.Status.DECLINED
        row.save(update_fields=['status'])
    messages.success(request, tr('Решение сохранено'))
    return redirect('moderation')


@require_POST
@admin_required
def unban(request, pk):
    get_object_or_404(Ban, pk=pk).delete()
    messages.success(request, tr('Запрет снят'))
    return redirect('moderation')
