import csv
from datetime import date
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import F, Q, Sum
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import User
from animals.forms import ReviewForm
from animals.models import Animal, FosterApplication, Shelter
from core.i18n import tr
from core.images import file_response
from core.utils import form_page, is_admin
from notifications.models import Category
from notifications.service import notify_user
from payments.views import safe_cell
from volunteers.access import can_manage, is_manager, managed_shelters
from volunteers.models import ShelterStaff, Task, VolunteerProfile
from .forms import DocumentForm, FinanceForm, IntakeForm, ShelterCardForm, StaffForm, SupplyForm, SupplyMoveForm
from .models import AnimalDocument, FinanceEntry, Supply, SupplyMove


def own_shelter(check):
    """Открыть страницу только сотруднику этого приюта. Приют попадает в request.shelter."""
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapper(request, pk, *args, **kwargs):
            if not check(request.user, pk):
                raise PermissionDenied
            request.shelter = get_object_or_404(Shelter, pk=pk)
            return view(request, *args, **kwargs)
        return wrapper
    return decorator


staff_only = own_shelter(can_manage)
manager_only = own_shelter(is_manager)


def page(request, template, **context):
    return render(request, f'crm/{template}.html', {
        'shelter': request.shelter, 'is_manager': is_manager(request.user, request.shelter.pk), **context})


@login_required
def cabinet(request):
    """Один приют открываем сразу, из нескольких даём выбрать."""
    rows = Shelter.objects.all() if is_admin(request.user) else Shelter.objects.filter(pk__in=managed_shelters(request.user))
    if not is_admin(request.user) and (request.user.role != User.Role.SHELTER or not rows):
        raise PermissionDenied
    if len(rows) == 1:
        return redirect('crm-shelter', rows[0].pk)
    return render(request, 'crm/choose.html', {'shelters': rows})


@staff_only
def overview(request):
    row = request.shelter
    adopted = FosterApplication.objects.filter(animal__shelter=row, status='approved', application_type='adoption')
    this_month = timezone.localdate().replace(day=1)
    ages = [(item.reviewed_at.date() - item.animal.created_at.date()).days for item in adopted.exclude(reviewed_at=None).select_related('animal')]
    months = []
    first = this_month
    for _ in range(6):
        months.append({'day': first, 'arrived': row.intakes.filter(arrived_on__year=first.year, arrived_on__month=first.month).count(),
                       'adopted': adopted.filter(reviewed_at__year=first.year, reviewed_at__month=first.month).count()})
        first = date(first.year - (first.month == 1), first.month - 1 or 12, 1)
    return page(request, 'overview', residents=row.residents.count(), free=row.free_places, months=months,
                adopted=row.animals.filter(status=Animal.Status.ADOPTED).count(),
                on_foster=row.animals.filter(status=Animal.Status.ON_FOSTER).count(), average=round(sum(ages) / len(ages)) if ages else None,
                waiting=FosterApplication.objects.filter(animal__shelter=row, status='pending').count(),
                low=[item for item in row.supplies.all() if item.is_low],
                funds=row.funds.all()[:5])


@staff_only
def card(request):
    form = ShelterCardForm(request.POST or None, request.FILES or None, instance=request.shelter)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, tr('Карточка приюта сохранена'))
        return redirect('crm-shelter', request.shelter.pk)
    return form_page(request, form, 'Карточка приюта', 'crm-shelter', request.shelter.pk)


# --- Подопечные ---

@staff_only
def animals(request):
    return page(request, 'animals', animals=request.shelter.animals.prefetch_related('documents'))


@staff_only
def animal(request, animal_id):
    row = get_object_or_404(request.shelter.animals, pk=animal_id)
    form = DocumentForm(request.POST or None, request.FILES or None, initial={'day': timezone.localdate()})
    if request.method == 'POST' and form.is_valid():
        form.instance.animal = row
        form.save()
        messages.success(request, tr('Запись добавлена'))
        return redirect('crm-animal', request.shelter.pk, animal_id)
    return page(request, 'animal', animal=row, form=form, documents=row.documents.all(), intakes=row.intakes.all())


@staff_only
def animal_document(request, item_id):
    row = get_object_or_404(AnimalDocument, pk=item_id, animal__shelter=request.shelter)
    if not row.document:
        raise Http404
    return file_response(row.document, f'document-{item_id}')


@staff_only
def intakes(request):
    return page(request, 'intakes', intakes=request.shelter.intakes.select_related('animal'))


@staff_only
def intake_form(request):
    form = IntakeForm(request.POST or None, request.FILES or None, initial={'arrived_on': timezone.localdate()})
    if request.shelter.free_places == 0:
        messages.info(request, tr('Свободных мест сейчас нет.'))
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        with transaction.atomic():
            form.instance.shelter, form.instance.user = request.shelter, request.user
            form.instance.animal = Animal.objects.create(
                shelter=request.shelter, added_by=request.user, name=data['name'], species=data['species'], age_months=data['age_months'],
                description=data['description'], photo=data['photo'], health_status=data['condition'][:255])
            form.save()
        messages.success(request, tr('Поступление записано, анкета создана'))
        return redirect('crm-animal', request.shelter.pk, form.instance.animal_id)
    return form_page(request, form, 'Новое поступление', 'crm-intakes', request.shelter.pk)


@staff_only
def applications(request):
    rows = FosterApplication.objects.filter(animal__shelter=request.shelter).select_related('animal', 'user')
    return page(request, 'applications', applications=rows, review_form=ReviewForm())


# --- Запасы ---

@staff_only
def supplies(request):
    today = timezone.localdate()
    return page(request, 'supplies', supplies=request.shelter.supplies.all(), today=today,
                gifts=request.shelter.gift_orders.filter(status__in=['paid', 'shipped', 'delivered']).order_by('-pk')[:10])


@staff_only
def supply_form(request, item_id=None):
    row = get_object_or_404(request.shelter.supplies, pk=item_id) if item_id else None
    form = SupplyForm(request.POST or None, instance=row)
    if row:
        del form.fields['quantity']  # Остаток меняется только через приход и расход.
    if request.method == 'POST' and form.is_valid():
        form.instance.shelter = request.shelter
        with transaction.atomic():
            saved = form.save()
            if not item_id and saved.quantity:
                saved.moves.create(change=saved.quantity, comment='Начальный остаток', user=request.user)
        return redirect('crm-supplies', request.shelter.pk)
    return form_page(request, form, 'Запас', 'crm-supplies', request.shelter.pk)


@staff_only
def supply(request, item_id):
    row = get_object_or_404(request.shelter.supplies, pk=item_id)
    form = SupplyMoveForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        change = form.cleaned_data['change']
        with transaction.atomic():
            done = change and Supply.objects.filter(pk=row.pk, quantity__gte=-change).update(quantity=F('quantity') + change)
            if done:
                SupplyMove.objects.create(supply=row, change=change, comment=form.cleaned_data['comment'], user=request.user)
        if done:
            return redirect('crm-supply', request.shelter.pk, item_id)
        form.add_error('change', tr('Столько списать нельзя.'))
    return page(request, 'supply', supply=row, form=form, moves=row.moves.select_related('user')[:30])


# --- Финансы: только менеджер ---

def month_from(text):
    try:
        year, month = text.split('-')
        return date(int(year), int(month), 1)
    except ValueError:
        return timezone.localdate().replace(day=1)


@manager_only
def finance(request):
    month = month_from(request.GET.get('month', ''))
    rows = request.shelter.finances.filter(day__year=month.year, day__month=month.month)

    def total(entries, **where):
        return entries.filter(**where).aggregate(total=Sum('amount'))['total'] or 0

    if request.GET.get('export'):
        return finance_csv(rows, month)
    everything = request.shelter.finances.all()
    parts = [{'label': label, 'income': total(rows, category=value, kind='income'), 'expense': total(rows, category=value, kind='expense')}
             for value, label in FinanceEntry.Category.choices]
    return page(request, 'finance', month=month, rows=rows, income=total(rows, kind='income'), expense=total(rows, kind='expense'),
                balance=total(everything, kind='income') - total(everything, kind='expense'),
                parts=[part for part in parts if part['income'] or part['expense']],
                funds=request.shelter.funds.all())


def finance_csv(rows, month):
    response = HttpResponse(content_type='text/csv; charset=utf-8',
                            headers={'Content-Disposition': f'attachment; filename="finance-{month:%Y-%m}.csv"'})
    response.write('\ufeff')
    table = csv.writer(response, delimiter=';')
    table.writerow(['Дата', 'Вид', 'Статья', 'Сумма', 'Комментарий'])
    for row in rows:
        table.writerow([f'{row.day:%d.%m.%Y}', row.get_kind_display(), row.get_category_display(), row.amount, safe_cell(row.comment)])
    return response


@manager_only
def finance_form(request):
    form = FinanceForm(request.POST or None, initial={'day': timezone.localdate(), 'kind': 'expense'})
    if request.method == 'POST' and form.is_valid():
        form.instance.shelter = request.shelter
        form.save()
        return redirect('crm-finance', request.shelter.pk)
    return form_page(request, form, 'Доход или расход', 'crm-finance', request.shelter.pk)


@require_POST
@manager_only
def finance_delete(request, item_id):
    get_object_or_404(request.shelter.finances, pk=item_id, payment=None).delete()
    messages.success(request, tr('Запись удалена'))
    return redirect('crm-finance', request.shelter.pk)


# --- Люди ---

@staff_only
def people(request):
    form = StaffForm(request.POST or None)
    if request.method == 'POST':
        if not is_manager(request.user, request.shelter.pk):
            raise PermissionDenied
        if form.is_valid():
            person = form.cleaned_data['username']
            with transaction.atomic():
                row, created = ShelterStaff.objects.get_or_create(shelter=request.shelter, user=person,
                                                                  defaults={'position': form.cleaned_data['position']})
                if not created and not last_manager(row, form.cleaned_data['position']):
                    row.position = form.cleaned_data['position']
                    row.save(update_fields=['position'])
                if person.role == User.Role.USER:
                    person.role = User.Role.SHELTER
                    person.save(update_fields=['role'])
            notify_user(person, Category.APPLICATIONS, 'Вас добавили в приют', f'{request.shelter.name} · {row.get_position_display()}',
                        reverse('crm-shelter', args=[request.shelter.pk]))
            messages.success(request, tr('Сотрудник добавлен'))
            return redirect('crm-people', request.shelter.pk)
    done = Q(assigned_tasks__shelter=request.shelter)
    volunteers = VolunteerProfile.objects.filter(done | Q(teams__shelter=request.shelter)).select_related('user').distinct()
    return page(request, 'people', form=form, staff=request.shelter.volunteer_staff.select_related('user'), volunteers=volunteers,
                tasks=Task.objects.filter(shelter=request.shelter, status__in=['open', 'assigned']).select_related('assignee__user'))


def last_manager(row, position=''):
    """Последнего менеджера нельзя убрать, иначе приютом некому управлять."""
    return row.position == 'manager' and position != 'manager' and row.shelter.volunteer_staff.filter(position='manager').count() == 1


@require_POST
@staff_only
def staff_remove(request, item_id):
    row = get_object_or_404(request.shelter.volunteer_staff.select_related('user'), pk=item_id)
    if row.user_id != request.user.pk and not is_manager(request.user, request.shelter.pk):
        raise PermissionDenied
    if last_manager(row) and not is_admin(request.user):
        messages.error(request, tr('Это единственный менеджер приюта. Сначала назначьте другого.'))
        return redirect('crm-people', request.shelter.pk)
    row.delete()
    if row.user.role == User.Role.SHELTER and not row.user.shelter_memberships.exists():
        row.user.role = User.Role.USER
        row.user.save(update_fields=['role'])
    messages.success(request, tr('Сотрудник удалён из приюта'))
    if row.user_id == request.user.pk:
        return redirect('profile')
    return redirect('crm-people', request.shelter.pk)
