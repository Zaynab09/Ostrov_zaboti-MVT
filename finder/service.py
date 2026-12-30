"""Поиск потерянного питомца по фотографии."""
from datetime import timedelta

from django.db.models import Q
from django.urls import reverse

from animals.geography import distance_km
from animals.models import Animal, LostFound
from notifications.models import Category
from notifications.service import notify_user
from . import vision
from .models import Match, PhotoVector

ALERT = 0.62  # С такого сходства сообщаем авторам объявлений.
SHOW = 0.35  # Менее похожие фотографии в поиске не показываем.
MAX_KM = 30


def remember(row):
    """Посчитать описание фотографии объявления или анкеты и сохранить его."""
    source = {'notice': row} if isinstance(row, LostFound) else {'animal': row}
    known = PhotoVector.objects.filter(**source).first()
    if not row.photo:
        if known:
            known.delete()
        return None
    if known and known.photo == row.photo.name:
        return known
    with row.photo.open('rb') as file:
        data = vision.embed(file)
    return PhotoVector.objects.update_or_create(**source, defaults={'photo': row.photo.name, 'data': data})[0]


def search(file, species=''):
    """Найти похожих: объявления «найден» и животные в приютах."""
    target = vision.embed(file)
    rows = PhotoVector.objects.filter(
        Q(notice__post_type=LostFound.Type.FOUND, notice__is_resolved=False)
        | Q(animal__isnull=False) & ~Q(animal__status=Animal.Status.ADOPTED)).select_related('notice', 'animal__shelter')
    if species:
        rows = rows.filter(Q(notice__species=species) | Q(animal__species=species))
    found = [{'notice': row.notice, 'animal': row.animal, 'score': vision.similarity(target, row.data)} for row in rows]
    found = sorted((item for item in found if item['score'] >= SHOW), key=lambda item: -item['score'])[:12]
    for item in found:
        item['percent'] = round(item['score'] * 100)
    return found


def close_enough(lost, found):
    """Район и дата: найти раньше, чем потеряли, нельзя. Один день оставляем на ошибку."""
    if not lost.event_date - timedelta(days=1) <= found.event_date <= lost.event_date + timedelta(days=90):
        return False
    if None in (lost.public_latitude, found.public_latitude):
        return True
    return distance_km(lost.public_latitude, lost.public_longitude, found.public_latitude, found.public_longitude) <= MAX_KM


def compare(notice):
    """Сравнить новое объявление с противоположными и сообщить обоим авторам о похожих."""
    vector = remember(notice)
    if vector is None or notice.is_resolved:
        return
    other_type = LostFound.Type.FOUND if notice.post_type == LostFound.Type.LOST else LostFound.Type.LOST
    others = PhotoVector.objects.filter(notice__post_type=other_type, notice__is_resolved=False, notice__species=notice.species).exclude(
        notice__author=notice.author).select_related('notice__author')
    for row in others:
        lost, found = (notice, row.notice) if notice.post_type == LostFound.Type.LOST else (row.notice, notice)
        score = vision.similarity(vector.data, row.data)
        if score < ALERT or not close_enough(lost, found):
            continue
        _, created = Match.objects.update_or_create(lost=lost, found=found, defaults={'score': score})
        if created:
            for mine, other in ((lost, found), (found, lost)):
                notify_user(mine.author, Category.MATCHES, 'Похожий питомец в объявлениях', f'{other.public_title} · {round(score * 100)}%',
                            reverse('notice', args=[mine.pk]))


def visible_matches(notice, user):
    """Совпадения видит только автор объявления."""
    if user.pk != notice.author_id:
        return []
    side, other = ('lost', 'found') if notice.post_type == LostFound.Type.LOST else ('found', 'lost')
    rows = list(Match.objects.filter(**{side: notice, f'{other}__is_resolved': False}).exclude(status=Match.Status.DISMISSED).select_related(other))
    for row in rows:
        row.other, row.percent = getattr(row, other), round(row.score * 100)
    return [row for row in rows if row.other.photo]
