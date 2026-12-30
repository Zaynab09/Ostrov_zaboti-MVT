"""Напоминания по расписанию. Ключ уведомления не даёт отправить одно и то же дважды."""
import logging
from datetime import timedelta

from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from .models import Category
from .service import notify_user

logger = logging.getLogger(__name__)


def vaccinations():
    from clinic.models import Vaccination
    today = timezone.localdate()
    rows = Vaccination.objects.select_related('pet__owner').filter(next_due_date__range=(today - timedelta(days=30), today + timedelta(days=7)))
    for row in rows:
        # Более свежая прививка той же вакциной снимает напоминание.
        if row.pet.vaccinations.filter(vaccine_name=row.vaccine_name, date_given__gt=row.date_given).exists():
            continue
        late = row.next_due_date <= today
        notify_user(row.pet.owner, Category.HEALTH, 'Пора сделать прививку' if late else 'Скоро прививка',
                    f'{row.pet.name} · {row.vaccine_name} · {row.next_due_date:%d.%m.%Y}', reverse('pet', args=[row.pet_id]),
                    key=f'vaccine:{row.pk}:{row.next_due_date}:{"due" if late else "soon"}')


def medical_records():
    from clinic.models import MedicalRecord
    today = timezone.localdate()
    for row in MedicalRecord.objects.select_related('pet__owner').filter(remind_on__range=(today - timedelta(days=7), today)):
        notify_user(row.pet.owner, Category.HEALTH, 'Напоминание из медкарты', f'{row.pet.name} · {row.title}',
                    reverse('pet', args=[row.pet_id]), key=f'record:{row.pk}:{row.remind_on}')


def appointments():
    from clinic.models import Appointment
    now = timezone.now()
    rows = Appointment.objects.select_related('patient', 'pet', 'doctor__user').filter(
        status__in=['pending', 'confirmed'], appointment_date__range=(now, now + timedelta(hours=24)))
    for row in rows:
        moment = timezone.localtime(row.appointment_date)
        text = f'{moment:%d.%m.%Y %H:%M} · {row.pet.name} · {row.doctor.user.username}'
        for user in (row.patient, row.doctor.user):
            notify_user(user, Category.HEALTH, 'Приём в ближайшие сутки', text, reverse('appointments'),
                        key=f'visit:{row.pk}:{moment:%Y%m%d%H%M}')


def volunteer_tasks():
    from volunteers.models import Event, Task
    now = timezone.now()
    soon = (now, now + timedelta(hours=24))
    for row in Task.objects.select_related('assignee__user').filter(status='assigned', starts_at__range=soon):
        notify_user(row.assignee.user, Category.TASKS, 'Скоро ваше задание', f'{row.title} · {timezone.localtime(row.starts_at):%d.%m.%Y %H:%M}',
                    reverse('volunteer-task', args=[row.pk]), key=f'task:{row.pk}:{row.starts_at:%Y%m%d%H}')
    for row in Event.objects.filter(status='scheduled', starts_at__range=soon):
        for item in row.participations.select_related('volunteer__user').filter(status='registered'):
            notify_user(item.volunteer.user, Category.TASKS, 'Скоро мероприятие', f'{row.title} · {timezone.localtime(row.starts_at):%d.%m.%Y %H:%M}',
                        reverse('volunteer-event', args=[row.pk]), key=f'event:{row.pk}:{row.starts_at:%Y%m%d%H}')


def aftercare():
    from aftercare.models import Step
    today = timezone.localdate()
    rows = Step.objects.select_related('followup__owner', 'followup__animal').filter(
        done_at=None, followup__is_active=True, due_on__range=(today - timedelta(days=14), today + timedelta(days=1)))
    for row in rows:
        notify_user(row.followup.owner, Category.AFTERCARE, 'Напоминание о питомце', f'{row.followup.animal.name} · {row.title}',
                    reverse('followup', args=[row.followup_id]), key=f'step:{row.pk}:{row.due_on}')


def recurring_donations():
    from payments.models import Fund, RecurringDonation
    from payments.service import next_date
    today = timezone.localdate()
    for row in RecurringDonation.objects.select_related('user', 'fund').filter(is_active=True, next_on__lte=today):
        if row.fund.status == Fund.Status.ACTIVE:
            notify_user(row.user, Category.FUNDS, 'Время регулярного пожертвования', f'{row.fund.title} · {row.amount} сом.',
                        reverse('recurring-pay', args=[row.pk]), key=f'recurring:{row.pk}:{row.next_on}')
        row.next_on = next_date(row.next_on, row.interval, today)
        row.save(update_fields=['next_on'])


def regular_deliveries():
    from market.regular import create_due_orders
    create_due_orders()


def supplies():
    from crm.models import Supply
    from volunteers.access import shelter_team
    from django.db.models import F
    today = timezone.localdate()
    for row in Supply.objects.select_related('shelter').filter(Q(quantity__lte=F('minimum'), minimum__gt=0) | Q(expires_on__lte=today + timedelta(days=14))):
        low = row.quantity <= row.minimum and row.minimum > 0
        for user in shelter_team(row.shelter_id):
            notify_user(user, Category.APPLICATIONS, 'Запасы заканчиваются' if low else 'Истекает срок годности', f'{row.shelter.name} · {row.name}',
                        reverse('crm-supplies', args=[row.shelter_id]), key=f'supply:{row.pk}:{low}:{today:%G%V}')


ALL = (vaccinations, medical_records, appointments, volunteer_tasks, aftercare, recurring_donations, regular_deliveries, supplies)


def run_all():
    """Ошибка в одном виде напоминаний не мешает остальным."""
    failed = []
    for step in ALL:
        try:
            step()
        except Exception:
            logger.exception('Напоминания не отправлены: %s', step.__name__)
            failed.append(step.__name__)
    return failed
