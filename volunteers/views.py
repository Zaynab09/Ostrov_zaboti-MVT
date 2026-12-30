import calendar
from datetime import date, datetime, timedelta

from django.contrib import messages
from django.db.models import Count, Q, Sum
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import User
from animals.models import Shelter
from core.i18n import tr
from core.images import private
from core.utils import is_admin, post_action
from . import workflow
from .access import (can_manage, is_member, is_staff, is_volunteer, managed_shelters, member_required, profile_required,
                     require_shelter, staff_required)
from .certificates import render_certificate
from .forms import ApplyForm, DAYS, EventForm, FosterOfferForm, HistoryFilter, TaskFilter, TaskForm, TeamForm, VolunteerProfileForm
from .models import Certificate, Contribution, Event, FosterOffer, Participation, Task, Team, TeamMembership, VolunteerProfile


def attempt(request, action, *args, success):
    """Выполнить действие и показать понятное сообщение, если правила его не допускают."""
    try:
        action(*args)
    except workflow.Conflict as error:
        messages.error(request, str(error))
    else:
        messages.success(request, tr(success))


def page(request, template, **context):
    return render(request, f'volunteers/{template}.html', {
        'is_staff': is_staff(request.user), 'is_volunteer': is_volunteer(request.user), **context})


def form_page(request, form, title, back, **extra):
    return render(request, 'form_page.html', {'form': form, 'title': title, 'back': reverse(back), **extra})


# --- Анкета и передержка ---

@post_action
def become(request):
    """Обычный пользователь сам становится волонтёром."""
    if request.user.role == User.Role.USER:
        request.user.role = User.Role.VOLUNTEER
        request.user.save(update_fields=['role'])
        messages.success(request, tr('Теперь вы волонтёр. Заполните анкету.'))
        return redirect('volunteer-profile')
    messages.error(request, tr('У вас уже есть другая роль.'))
    return redirect('volunteers')


@member_required
def profile(request):
    if not is_volunteer(request.user):
        return redirect('volunteers')
    row = VolunteerProfile.objects.filter(user=request.user).first()
    form = VolunteerProfileForm(request.POST or None, instance=row)
    if request.method == 'POST' and form.is_valid():
        form.instance.user = request.user
        form.save()
        messages.success(request, tr('Анкета сохранена'))
        return redirect('volunteers')
    return form_page(request, form, 'Анкета волонтёра', 'volunteers',
                     intro='' if row else 'Заполните анкету, чтобы откликаться на задания.')


@member_required
def offers(request):
    user = request.user
    rows = FosterOffer.objects.select_related('volunteer__user').order_by('starts_on', 'pk')
    if is_volunteer(user):
        rows = rows.filter(volunteer__user=user)
    elif not is_admin(user):
        rows = rows.filter(active=True, ends_on__gte=timezone.localdate(), volunteer__user__role=User.Role.VOLUNTEER,
                           volunteer__user__is_active=True)
    return page(request, 'offers', offers=rows)


@profile_required
def offer_form(request, pk=None):
    row = get_object_or_404(FosterOffer, pk=pk, volunteer=request.volunteer) if pk else None
    form = FosterOfferForm(request.POST or None, instance=row)
    if request.method == 'POST' and form.is_valid():
        form.instance.volunteer = request.volunteer
        form.save()
        messages.success(request, tr('Предложение сохранено'))
        return redirect('volunteer-offers')
    return form_page(request, form, 'Предложить передержку', 'volunteer-offers')


# --- Задания ---

def visible_tasks(user):
    rows = Task.objects.select_related('shelter', 'animal', 'assignee__user')
    if is_admin(user):
        return rows
    seen = Q(status=Task.Status.OPEN)
    seen |= Q(applications__volunteer__user=user) if is_volunteer(user) else Q(shelter_id__in=managed_shelters(user))
    return rows.filter(seen).distinct()


def tasks(request):
    if not is_member(request.user):
        return render(request, 'volunteers/welcome.html')
    rows, params = visible_tasks(request.user), request.GET
    filters = (('kind', Task.Kind), ('status', Task.Status), ('urgency', Task.Urgency))
    for name, options in filters:
        if params.get(name) in options.values:
            rows = rows.filter(**{name: params[name]})
    if district := params.get('district', '').strip().casefold():
        rows = [t for t in rows if district in t.district.casefold()]
    return page(request, 'tasks', tasks=rows, filter=TaskFilter(params))


@member_required
def task(request, pk):
    row = get_object_or_404(visible_tasks(request.user), pk=pk)
    manage = can_manage(request.user, row.shelter_id)
    applications = row.applications.select_related('volunteer__user').order_by('created_at', 'pk')
    mine = applications.filter(volunteer__user=request.user).first()
    skills = dict(VolunteerProfile.Skill.choices)
    if manage:
        applications = list(applications)
        for item in applications:
            item.skills = ', '.join(tr(skills.get(s, s)) for s in item.volunteer.skills)
            item.hours = '; '.join(f"{tr(DAYS[s['weekday']])} {s['start']}–{s['end']}" for s in item.volunteer.availability)
    return page(request, 'task', task=row, can_manage=manage, applications=applications if manage else [], mine=mine,
                can_apply=is_volunteer(request.user) and row.status == 'open' and (not mine or mine.status == 'withdrawn'),
                form=ApplyForm(), show_route=manage or (row.assignee and row.assignee.user_id == request.user.pk))


@staff_required
def task_form(request):
    form = TaskForm(request.POST or None, user=request.user)
    if request.method == 'POST' and form.is_valid():
        row = form.save()
        workflow.announce(row)
        return redirect('volunteer-task', row.pk)
    return form_page(request, form, 'Новое задание', 'volunteers')


@require_POST
@profile_required
def task_apply(request, pk):
    get_object_or_404(visible_tasks(request.user), pk=pk)
    form = ApplyForm(request.POST)
    if form.is_valid():
        attempt(request, workflow.apply, pk, request.volunteer, form.cleaned_data['message'], success='Отклик отправлен')
    else:
        messages.error(request, tr('Сообщение слишком длинное.'))
    return redirect('volunteer-task', pk)


@require_POST
@profile_required
def task_withdraw(request, pk):
    get_object_or_404(visible_tasks(request.user), pk=pk)
    attempt(request, workflow.withdraw, pk, request.volunteer, success='Отклик отозван')
    # Закрытое задание после отзыва могло стать невидимым.
    return redirect('volunteers')


def managed(request, model, pk):
    row = get_object_or_404(model, pk=pk)
    require_shelter(request.user, row.shelter_id)
    return row


@require_POST
@staff_required
def task_assign(request, pk, application_id):
    managed(request, Task, pk)
    attempt(request, workflow.assign, pk, application_id, success='Волонтёр назначен')
    return redirect('volunteer-task', pk)


@require_POST
@staff_required
def task_complete(request, pk):
    managed(request, Task, pk)
    attempt(request, workflow.complete, pk, success='Задание выполнено, сертификат выдан')
    return redirect('volunteer-task', pk)


@require_POST
@staff_required
def task_cancel(request, pk):
    managed(request, Task, pk)
    attempt(request, workflow.cancel_task, pk, success='Задание отменено')
    return redirect('volunteer-task', pk)


# --- Команды ---

@member_required
def teams(request):
    joined = set(TeamMembership.objects.filter(volunteer__user=request.user).values_list('team_id', flat=True))
    return page(request, 'teams', teams=Team.objects.select_related('shelter').annotate(member_count=Count('volunteers')), joined=joined)


@staff_required
def team_form(request):
    form = TeamForm(request.POST or None, user=request.user)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, tr('Команда создана'))
        return redirect('volunteer-teams')
    return form_page(request, form, 'Новая команда', 'volunteer-teams')


@require_POST
@profile_required
def team_membership(request, pk):
    row, created = TeamMembership.objects.get_or_create(team=get_object_or_404(Team, pk=pk), volunteer=request.volunteer)
    if not created:
        row.delete()
    messages.success(request, tr('Вы в команде') if created else tr('Вы вышли из команды'))
    return redirect('volunteer-teams')


# --- Мероприятия ---

ACTIVE = (Participation.Status.REGISTERED, Participation.Status.ATTENDED)


@member_required
def events(request):
    """Календарь на месяц."""
    today = timezone.localdate()
    try:
        first = date.fromisoformat(request.GET.get('month', '') + '-01')
    except ValueError:
        first = today.replace(day=1)
    if not 2000 <= first.year <= 2100:
        first = today.replace(day=1)
    weeks = calendar.Calendar().monthdatescalendar(first.year, first.month)
    start = timezone.make_aware(datetime.combine(weeks[0][0], datetime.min.time()))
    end = timezone.make_aware(datetime.combine(weeks[-1][-1] + timedelta(days=1), datetime.min.time()))
    rows = list(Event.objects.select_related('shelter', 'team').filter(starts_at__lt=end, ends_at__gt=start).annotate(
        registered_count=Count('participations', filter=Q(participations__status__in=ACTIVE))))
    grid = [[{'date': day, 'other': day.month != first.month, 'today': day == today, 'events': [
        e for e in rows if e.status == Event.Status.SCHEDULED
        and timezone.localtime(e.starts_at).date() <= day <= timezone.localtime(e.ends_at).date()]} for day in week] for week in weeks]
    return page(request, 'events', grid=grid, month=first, events=rows, days=('Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'),
                previous=(first - timedelta(days=1)).strftime('%Y-%m'), following=(first + timedelta(days=32)).strftime('%Y-%m'))


@member_required
def event(request, pk):
    row = get_object_or_404(Event.objects.select_related('shelter', 'team').annotate(
        registered_count=Count('participations', filter=Q(participations__status__in=ACTIVE))), pk=pk)
    manage = can_manage(request.user, row.shelter_id)
    people = row.participations.select_related('volunteer__user').order_by('registered_at', 'pk')
    now = timezone.now()
    return page(request, 'event', event=row, can_manage=manage, participants=people if manage else [],
                mine=people.filter(volunteer__user=request.user).first(), started=row.starts_at <= now, finished=row.ends_at <= now)


@staff_required
def event_form(request):
    form = EventForm(request.POST or None, user=request.user)
    if request.method == 'POST' and form.is_valid():
        return redirect('volunteer-event', form.save().pk)
    return form_page(request, form, 'Новое мероприятие', 'volunteer-events')


@require_POST
@profile_required
def event_join(request, pk):
    get_object_or_404(Event, pk=pk)
    attempt(request, workflow.join_event, pk, request.volunteer, success='Вы записаны на мероприятие')
    return redirect('volunteer-event', pk)


@require_POST
@profile_required
def event_leave(request, pk):
    get_object_or_404(Event, pk=pk)
    attempt(request, workflow.leave_event, pk, request.volunteer, success='Запись отменена')
    return redirect('volunteer-event', pk)


@require_POST
@staff_required
def event_confirm(request, pk, participation_id):
    managed(request, Event, pk)
    attempt(request, workflow.confirm, pk, participation_id, success='Участие подтверждено, сертификат выдан')
    return redirect('volunteer-event', pk)


@require_POST
@staff_required
def event_cancel(request, pk):
    managed(request, Event, pk)
    attempt(request, workflow.cancel_event, pk, success='Мероприятие отменено')
    return redirect('volunteer-event', pk)


# --- История и сертификаты ---

def visible_contributions(user):
    rows = Contribution.objects.select_related('certificate', 'volunteer__user')
    if is_admin(user):
        return rows
    if is_volunteer(user):
        return rows.filter(volunteer__user=user)
    shelters = managed_shelters(user)
    return rows.filter(Q(task__shelter_id__in=shelters) | Q(participation__event__shelter_id__in=shelters))


@member_required
def history(request):
    rows = visible_contributions(request.user)
    shelters = Shelter.objects.all() if is_admin(request.user) else Shelter.objects.filter(pk__in=managed_shelters(request.user))
    if (chosen := request.GET.get('shelter', '')).isdecimal():
        rows = rows.filter(Q(task__shelter_id=chosen) | Q(participation__event__shelter_id=chosen))
    form = HistoryFilter(request.GET)
    form.fields['shelter'].queryset = shelters.order_by('name')
    return page(request, 'history', rows=rows, filter=form, total=rows.aggregate(total=Sum('points', default=0))['total'])


@member_required
def certificate(request, number):
    row = get_object_or_404(Certificate.objects.select_related('contribution'), number=number,
                            contribution__in=visible_contributions(request.user))
    return private(FileResponse(render_certificate(row), as_attachment=True, content_type='application/pdf',
                                filename=f'volunteer-{row.number}.pdf'))
