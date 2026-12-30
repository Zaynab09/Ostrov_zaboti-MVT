from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from animals.models import Shelter
from core.i18n import tr
from core.images import photo_response
from core.utils import is_admin, post_action
from notifications.models import Category
from notifications.service import notify_many, notify_user
from volunteers.access import can_manage, is_manager, shelter_team
from .forms import AnswerForm, HelpForm, ReportForm
from .models import FollowUp


def is_curator(user, row):
    """Сотрудник приюта, откуда питомец, или администратор."""
    shelter_id = row.animal.shelter_id
    return is_admin(user) or bool(shelter_id and can_manage(user, shelter_id))


def find(request, pk):
    row = get_object_or_404(FollowUp.objects.select_related('animal__shelter', 'owner'), pk=pk)
    if row.owner_id != request.user.pk and not is_curator(request.user, row):
        raise Http404
    return row


@login_required
def followup(request, pk):
    row = find(request, pk)
    today = timezone.localdate()
    steps = list(row.steps.all())
    groups = [{'title': title, 'steps': [step for step in steps if step.kind == kind]} for kind, title in row.steps.model.Kind.choices]
    return render(request, 'aftercare/followup.html', {
        'followup': row, 'groups': [group for group in groups if group['steps']], 'today': today, 'owned': row.owner_id == request.user.pk,
        'done': sum(step.done_at is not None for step in steps), 'total': len(steps), 'can_answer': is_curator(request.user, row),
        'reports': row.reports.all(), 'help_requests': row.help_requests.select_related('answered_by'),
        'report_form': ReportForm(), 'help_form': HelpForm(), 'answer_form': AnswerForm()})


@login_required
def my_followups(request):
    return render(request, 'aftercare/list.html', {'followups': request.user.followups.select_related('animal')})


@login_required
def shelter_followups(request, pk):
    if not can_manage(request.user, pk):
        raise PermissionDenied
    rows = FollowUp.objects.filter(animal__shelter_id=pk).select_related('animal', 'owner').prefetch_related('help_requests')
    for row in rows:
        row.waiting = any(not item.answer for item in row.help_requests.all())
    return render(request, 'aftercare/shelter.html', {
        'shelter': get_object_or_404(Shelter, pk=pk), 'followups': rows, 'is_manager': is_manager(request.user, pk)})


def own(request, pk):
    return get_object_or_404(FollowUp.objects.select_related('animal'), pk=pk, owner=request.user)


def tell_shelter(row, title, text):
    notify_many(shelter_team(row.animal.shelter_id), Category.AFTERCARE, title, f'{row.animal.name} · {text}'[:300], reverse('followup', args=[row.pk]))


@post_action
def toggle_step(request, pk, step_id):
    step = get_object_or_404(own(request, pk).steps, pk=step_id)
    step.done_at = None if step.done_at else timezone.now()
    step.save(update_fields=['done_at'])
    return redirect('followup', pk)


@post_action
def add_report(request, pk):
    row = own(request, pk)
    form = ReportForm(request.POST, request.FILES)
    if form.is_valid():
        form.instance.followup = row
        form.save()
        tell_shelter(row, 'Новости из нового дома', form.instance.text)
        messages.success(request, tr('Спасибо! Приют увидит ваш рассказ.'))
    else:
        messages.error(request, next(iter(form.errors.values()))[0])
    return redirect('followup', pk)


@login_required
def report_photo(request, pk, item_id):
    row = get_object_or_404(find(request, pk).reports.exclude(photo=''), pk=item_id)
    return photo_response(row.photo)


@post_action
def ask_help(request, pk):
    row = own(request, pk)
    form = HelpForm(request.POST)
    if form.is_valid():
        form.instance.followup = row
        form.save()
        tell_shelter(row, 'Просят помощи с питомцем', form.instance.get_kind_display())
        messages.success(request, tr('Запрос отправлен приюту'))
    else:
        messages.error(request, next(iter(form.errors.values()))[0])
    return redirect('followup', pk)


@post_action
def answer(request, pk, kind, item_id):
    """Ответ приюта на рассказ владельца или на просьбу о помощи."""
    row = find(request, pk)
    if not is_curator(request.user, row):
        raise PermissionDenied
    form = AnswerForm(request.POST)
    if form.is_valid():
        text = form.cleaned_data['text']
        if kind == 'help':
            item = get_object_or_404(row.help_requests, pk=item_id)
            item.answer, item.answered_by = text, request.user
        elif kind == 'report':
            item = get_object_or_404(row.reports, pk=item_id)
            item.reply = text
        else:
            raise Http404
        item.save()
        notify_user(row.owner, Category.AFTERCARE, 'Приют ответил вам', f'{row.animal.name} · {text}'[:300], reverse('followup', args=[pk]))
        messages.success(request, tr('Ответ отправлен'))
    return redirect('followup', pk)


@post_action
def finish(request, pk):
    row = find(request, pk)
    if not is_curator(request.user, row):
        raise PermissionDenied
    row.is_active = not row.is_active
    row.save(update_fields=['is_active'])
    return redirect('followup', pk)
