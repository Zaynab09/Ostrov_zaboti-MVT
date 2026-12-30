"""Правила переписки: кто с кем говорит, ограничения против спама и блокировки."""
from datetime import timedelta

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from animals.models import LostFound, Shelter
from clinic.models import DoctorProfile
from core.i18n import tr
from core.utils import logger
from notifications.models import Category
from notifications.service import notify_user, site_admins
from volunteers.access import is_staff, shelter_team
from volunteers.models import VolunteerProfile
from .models import Ban, Block, Conversation, Message

PER_MINUTE = 10  # сообщений от одного человека
NEW_PER_DAY = 10  # новых диалогов от одного человека


class Refused(Exception):
    def __init__(self, text):
        super().__init__(tr(text))


def group(pk):
    return f'conversation-{pk}'


def recipients(kind, pk, user):
    """Кому пишем: люди, тема и ссылка. Телефоны и адреса сюда не попадают."""
    if kind == 'notice':
        row = get_object_or_404(LostFound, pk=pk)
        return [row.author], row.public_title, reverse('notice', args=[pk])
    if kind == 'shelter':
        row = get_object_or_404(Shelter, pk=pk)
        return shelter_team(pk), row.name, reverse('shelter', args=[pk])
    if kind == 'doctor':
        row = get_object_or_404(DoctorProfile.objects.select_related('user'), pk=pk)
        return [row.user], row.user.username, reverse('doctor', args=[pk])
    if kind == 'volunteer':
        if not is_staff(user):
            raise Refused('Волонтёрам пишут сотрудники приютов.')
        row = get_object_or_404(VolunteerProfile.objects.select_related('user'), pk=pk)
        return [row.user], row.user.username, ''
    return list(site_admins()), 'Администрация сайта', ''


def check_ban(user):
    ban = Ban.objects.filter(user=user, until__gt=timezone.now()).first()
    if ban:
        raise Refused('Администратор временно запретил вам писать сообщения.')


@transaction.atomic
def open_conversation(kind, pk, user):
    """Найти диалог или начать новый."""
    people, title, url = recipients(kind, pk, user)
    people = {person.pk: person for person in people if person.is_active and person.pk != user.pk}
    if not people:
        raise Refused('Здесь пока некому ответить.')
    key = f'{kind}:{pk}:{user.pk}'
    row = Conversation.objects.filter(key=key).first()
    if row is None:
        check_ban(user)
        day_ago = timezone.now() - timedelta(days=1)
        if Conversation.objects.filter(key__endswith=f':{user.pk}', updated_at__gt=day_ago).count() >= NEW_PER_DAY:
            raise Refused('Сегодня вы начали много диалогов. Продолжите завтра.')
        row = Conversation.objects.create(key=key, title=title[:200], url=url)
        row.members.create(user=user)
    for person in people.values():
        # Новые сотрудники приюта тоже увидят этот диалог.
        row.members.get_or_create(user=person)
    return row


@transaction.atomic
def send_message(conversation, author, text):
    """Проверить и сохранить сообщение, затем показать его собеседникам."""
    text = text.strip()
    if not text or len(text) > 2000:
        raise Refused('Напишите сообщение до 2000 символов.')
    check_ban(author)
    User.objects.select_for_update().get(pk=author.pk)
    now = timezone.now()
    recent = Message.objects.filter(author=author, created_at__gt=now - timedelta(minutes=1))
    if recent.count() >= PER_MINUTE:
        raise Refused('Вы пишете слишком часто. Подождите минуту.')
    if Message.objects.filter(author=author, text=text, created_at__gt=now - timedelta(hours=1)).count() >= 3:
        raise Refused('Такое сообщение вы уже отправляли несколько раз.')
    others = [member.user for member in conversation.members.select_related('user').exclude(user=author)]
    stopped = set(Block.objects.filter(user__in=others, blocked=author).values_list('user_id', flat=True))
    readers = [person for person in others if person.pk not in stopped]
    if not readers:
        raise Refused('Собеседник больше не принимает ваши сообщения.')
    row = conversation.messages.create(author=author, text=text)
    Conversation.objects.filter(pk=conversation.pk).update(updated_at=now)
    conversation.members.filter(user=author).update(seen_at=now)
    url = reverse('conversation', args=[conversation.pk])
    for person in readers:
        # Пока прошлое уведомление об этом диалоге не прочитано, новое не создаём.
        if not person.notifications.filter(category=Category.MESSAGES, url=url, read_at=None).exists():
            notify_user(person, Category.MESSAGES, 'Новое сообщение', f'{author.username} · {conversation.title}', url)
    transaction.on_commit(lambda: broadcast(row))
    return row


def as_data(row):
    return {'id': row.pk, 'author': row.author.username, 'text': row.text, 'time': f'{timezone.localtime(row.created_at):%d.%m.%Y %H:%M}'}


def broadcast(row):
    try:
        async_to_sync(get_channel_layer().group_send)(group(row.conversation_id), {'type': 'chat.message', 'message': as_data(row)})
    except Exception:
        # Без Redis сообщение уже сохранено и появится после обновления страницы.
        logger.warning('Сообщение %s не показано сразу', row.pk, exc_info=True)


def visible_messages(conversation, user):
    blocked = user.blocks.values('blocked')
    return conversation.messages.filter(is_hidden=False).exclude(author__in=blocked).select_related('author')


def mark_seen(conversation, user):
    now = timezone.now()
    conversation.members.filter(user=user).update(seen_at=now)
    user.notifications.filter(category=Category.MESSAGES, url=reverse('conversation', args=[conversation.pk]), read_at=None).update(read_at=now)
