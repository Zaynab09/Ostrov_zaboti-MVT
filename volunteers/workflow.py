"""Правила волонтёрских заданий и мероприятий. Каждое действие выполняется целиком или не выполняется."""
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from core.i18n import tr
from notifications.models import Category
from notifications.service import notify_many, notify_user
from .access import shelter_team
from .models import Application, Certificate, Contribution, Event, Participation, Task, TeamMembership


class Conflict(Exception):
    """Текущее состояние не допускает это действие."""

    def __init__(self, text):
        super().__init__(tr(text))


def lock(model, pk):
    return model.objects.select_for_update().get(pk=pk)


def check_equipment(task, volunteer):
    if task.requires_car and not volunteer.has_car:
        raise Conflict('Для задания требуется автомобиль.')
    if task.requires_carrier and not volunteer.has_carrier:
        raise Conflict('Для задания требуется переноска.')


def tell(volunteer, title, row, page='volunteer-task'):
    notify_user(volunteer.user, Category.TASKS, title, row.title, reverse(page, args=[row.pk]))


def announce(task):
    """Сообщить о новом задании волонтёрам, которым подходят район или навык."""
    from .models import VolunteerProfile
    people = [row.user for row in VolunteerProfile.objects.select_related('user').filter(user__role=User.Role.VOLUNTEER)
              if task.district in row.districts or task.kind in row.skills]
    notify_many(people, Category.TASKS, 'Новое задание для вас', f'{task.title} · {task.district}', reverse('volunteer-task', args=[task.pk]))


def is_over(task):
    return (task.ends_at or task.starts_at) <= timezone.now()


def record_contribution(*, volunteer, source, task=None, participation=None):
    lookup = {'task': task} if task else {'participation': participation}
    item, _ = Contribution.objects.get_or_create(**lookup, defaults={'volunteer': volunteer, 'points': 10 if task else 5})
    user = volunteer.user
    return Certificate.objects.get_or_create(contribution=item, defaults={
        'recipient_name': user.get_full_name() or user.get_username(), 'activity_title': source.title,
        'shelter_name': source.shelter.name})[0]


# --- Задания ---

@transaction.atomic
def apply(task_id, volunteer, message):
    task = lock(Task, task_id)
    item = task.applications.filter(volunteer=volunteer).first()
    if item and item.status != Application.Status.WITHDRAWN:
        return
    if task.status != Task.Status.OPEN or is_over(task):
        raise Conflict('Задание закрыто для откликов.')
    check_equipment(task, volunteer)
    if item:
        item.message, item.status = message, Application.Status.APPLIED
        item.save(update_fields=['message', 'status'])
    else:
        task.applications.create(volunteer=volunteer, message=message)
    notify_many(shelter_team(task.shelter_id), Category.TASKS, 'Новый отклик на задание', f'{task.title} · {volunteer.user.username}',
                reverse('volunteer-task', args=[task.pk]))


@transaction.atomic
def withdraw(task_id, volunteer):
    task = lock(Task, task_id)
    item = task.applications.filter(volunteer=volunteer).first()
    if not item or task.status != Task.Status.OPEN or item.status != Application.Status.APPLIED:
        raise Conflict('Отозвать можно только активный отклик на открытое задание.')
    item.status = Application.Status.WITHDRAWN
    item.save(update_fields=['status'])


@transaction.atomic
def assign(task_id, application_id):
    task = lock(Task, task_id)
    item = task.applications.select_related('volunteer__user').filter(pk=application_id).first()
    if not item or task.status != Task.Status.OPEN or item.status != Application.Status.APPLIED:
        raise Conflict('Выберите активный отклик на открытое задание.')
    if is_over(task):
        raise Conflict('Время выполнения задания истекло.')
    if not item.volunteer.user.is_active or item.volunteer.user.role != User.Role.VOLUNTEER:
        raise Conflict('Этот аккаунт больше не может выполнять задания.')
    check_equipment(task, item.volunteer)
    item.status = Application.Status.SELECTED
    item.save(update_fields=['status'])
    task.applications.filter(status=Application.Status.APPLIED).update(status=Application.Status.DECLINED)
    task.assignee, task.status = item.volunteer, Task.Status.ASSIGNED
    task.save(update_fields=['assignee', 'status'])
    tell(item.volunteer, 'Вас назначили на задание', task)


@transaction.atomic
def complete(task_id):
    task = lock(Task, task_id)
    if task.status not in (Task.Status.ASSIGNED, Task.Status.COMPLETED):
        raise Conflict('Сначала назначьте ответственного волонтёра.')
    if task.status == Task.Status.ASSIGNED:
        task.completed_at, task.status = timezone.now(), Task.Status.COMPLETED
        task.save(update_fields=['completed_at', 'status'])
        tell(task.assignee, 'Задание выполнено, спасибо!', task)
    return record_contribution(volunteer=task.assignee, source=task, task=task)


@transaction.atomic
def cancel_task(task_id):
    task = lock(Task, task_id)
    if task.status == Task.Status.COMPLETED:
        raise Conflict('Выполненное задание нельзя отменить.')
    task.status = Task.Status.CANCELLED
    task.save(update_fields=['status'])
    if task.assignee:
        tell(task.assignee, 'Задание отменено', task)
    task.applications.filter(status__in=(Application.Status.APPLIED, Application.Status.SELECTED)).update(
        status=Application.Status.DECLINED)


# --- Мероприятия ---

@transaction.atomic
def join_event(event_id, volunteer):
    event = lock(Event, event_id)
    item = event.participations.filter(volunteer=volunteer).first()
    if item and item.status != Participation.Status.CANCELLED:
        return
    if event.status != Event.Status.SCHEDULED or event.starts_at <= timezone.now():
        raise Conflict('Запись на мероприятие закрыта.')
    if event.team_id and not TeamMembership.objects.filter(team_id=event.team_id, volunteer=volunteer).exists():
        raise Conflict('Запись доступна участникам команды.')
    if event.participations.filter(status=Participation.Status.REGISTERED).count() >= event.capacity:
        raise Conflict('На мероприятии больше нет свободных мест.')
    if item:
        item.status, item.registered_at = Participation.Status.REGISTERED, timezone.now()
        item.save(update_fields=['status', 'registered_at'])
    else:
        event.participations.create(volunteer=volunteer)


@transaction.atomic
def leave_event(event_id, volunteer):
    event = lock(Event, event_id)
    item = event.participations.filter(volunteer=volunteer, status=Participation.Status.REGISTERED).first()
    if item:
        if event.starts_at <= timezone.now():
            raise Conflict('Мероприятие уже началось.')
        item.status = Participation.Status.CANCELLED
        item.save(update_fields=['status'])


@transaction.atomic
def confirm(event_id, participation_id):
    event = lock(Event, event_id)
    if event.status != Event.Status.SCHEDULED or event.ends_at > timezone.now():
        raise Conflict('Подтвердить участие можно после окончания мероприятия.')
    item = event.participations.select_related('volunteer__user').filter(pk=participation_id).first()
    if not item or item.status == Participation.Status.CANCELLED:
        raise Conflict('Участник отменил запись.')
    item.status = Participation.Status.ATTENDED
    item.save(update_fields=['status'])
    return record_contribution(volunteer=item.volunteer, source=event, participation=item)


@transaction.atomic
def cancel_event(event_id):
    event = lock(Event, event_id)
    if event.participations.filter(status=Participation.Status.ATTENDED).exists():
        raise Conflict('По мероприятию уже подтверждено участие.')
    event.status = Event.Status.CANCELLED
    event.save(update_fields=['status'])
    for item in event.participations.select_related('volunteer__user').filter(status=Participation.Status.REGISTERED):
        tell(item.volunteer, 'Мероприятие отменено', event, 'volunteer-event')
    event.participations.filter(status=Participation.Status.REGISTERED).update(status=Participation.Status.CANCELLED)
