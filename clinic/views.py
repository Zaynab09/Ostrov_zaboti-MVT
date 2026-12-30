from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Avg, Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from core.i18n import tr
from core.images import photo_response, private
from core.pdf import pdf_response
from core.utils import is_admin, post_action
from notifications.models import Category
from notifications.service import notify_user
from .forms import (AppointmentForm, DoctorFilter, DoctorForm, DoctorReviewForm, DoctorUpdateForm, GrantForm, PetForm, RecordForm,
                    ScheduleForm, VaccinationForm, WeightForm)
from .models import Appointment, DoctorProfile, DoctorSchedule, MedicalRecord, Pet, PetAccessGrant, PetPrivacySettings
from .passport_access import can_read_medical, can_write_medical, medical_pets


def form_page(request, form, title, back, **extra):
    return render(request, 'form_page.html', {'form': form, 'title': title, 'back': back, **extra})


# --- Врачи ---

def doctors(request):
    params = request.GET
    rows = DoctorProfile.objects.select_related('user').prefetch_related('schedules').annotate(
        rating=Avg('reviews__rating'), reviews_total=Count('reviews'))
    if params.get('home_visit'):
        rows = rows.filter(home_visit=True)
    orders = {'price': 'consultation_price', '-price': '-consultation_price', 'experience': '-experience_years'}
    rows = rows.order_by(orders.get(params.get('order'), '-is_available'), 'pk')
    if query := params.get('q', '').strip().casefold():
        rows = [d for d in rows if query in f'{d.user.username} {d.specialization} {d.bio or ""}'.casefold()]
    return render(request, 'clinic/doctors.html', {'doctors': rows, 'filter': DoctorFilter(params)})


def doctor(request, pk):
    row = get_object_or_404(DoctorProfile.objects.select_related('user'), pk=pk)
    user = request.user
    can_review = user.is_authenticated and not row.reviews.filter(user=user).exists() and Appointment.objects.filter(
        doctor=row, patient=user, status=Appointment.Status.COMPLETED).exists()
    form = DoctorReviewForm(request.POST if can_review and request.method == 'POST' else None)
    if request.method == 'POST':
        if not can_review:
            raise PermissionDenied
        if form.is_valid():
            form.instance.doctor, form.instance.user = row, user
            form.save()
            messages.success(request, tr('Спасибо за отзыв!'))
            return redirect('doctor', pk)
    return render(request, 'clinic/doctor.html', {
        'doctor': row, 'schedules': row.schedules.all(), 'reviews': row.reviews.select_related('user'),
        'rating': row.reviews.aggregate(value=Avg('rating'))['value'], 'can_review': can_review, 'form': form,
        'can_edit': is_admin(user) or row.user_id == user.pk})


def editable_doctor(request, pk):
    row = get_object_or_404(DoctorProfile, pk=pk)
    if not (is_admin(request.user) or (row.user_id == request.user.pk and request.user.role == 'doctor')):
        raise PermissionDenied
    return row


@login_required
def my_doctor_profile(request):
    if request.user.role != 'doctor' and not is_admin(request.user):
        raise PermissionDenied
    row = DoctorProfile.objects.filter(user=request.user).first()
    if row:
        return redirect('doctor', row.pk)
    form = DoctorForm(request.POST or None, request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        form.instance.user = request.user
        return redirect('doctor', form.save().pk)
    return form_page(request, form, 'Анкета врача', reverse('clinic'))


@login_required
def edit_doctor(request, pk):
    row = editable_doctor(request, pk)
    form = DoctorForm(request.POST or None, request.FILES or None, instance=row)
    if request.method == 'POST' and form.is_valid():
        form.save()
        return redirect('doctor', pk)
    return form_page(request, form, 'Анкета врача', reverse('doctor', args=[pk]))


@login_required
def schedule(request, pk):
    row = editable_doctor(request, pk)
    form = ScheduleForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        DoctorSchedule.objects.update_or_create(doctor=row, day_of_week=data['day_of_week'],
                                                defaults={'start_time': data['start_time'], 'end_time': data['end_time']})
        messages.success(request, tr('Расписание сохранено'))
        return redirect('doctor', pk)
    return form_page(request, form, 'Расписание приёма', reverse('doctor', args=[pk]))


@post_action
def remove_schedule(request, pk, day):
    editable_doctor(request, pk).schedules.filter(day_of_week=day).delete()
    return redirect('doctor', pk)


# --- Записи на приём ---

@login_required
def book(request, pk):
    row = get_object_or_404(DoctorProfile.objects.select_related('user'), pk=pk)
    if not request.user.pets.exists():
        messages.info(request, tr('Сначала добавьте питомца, а потом запишите его к врачу.'))
        return redirect('pet-add')
    form = AppointmentForm(request.POST or None, user=request.user, doctor=row, initial={'pet': request.GET.get('pet')})
    if request.method == 'POST':
        with transaction.atomic():
            # Блокировка врача не даёт двум людям занять одно время.
            DoctorProfile.objects.select_for_update().get(pk=pk)
            if form.is_valid():
                form.instance.patient, form.instance.doctor = request.user, row
                item = form.save()
                text = f'{item.pet.name} · {timezone.localtime(item.appointment_date):%d.%m.%Y %H:%M}'
                notify_user(request.user, Category.HEALTH, 'Вы записаны на приём', f'{text} · {row.user.username}', reverse('appointments'))
                notify_user(row.user, Category.HEALTH, 'Новая запись на приём', f'{text} · {request.user.username}', reverse('appointments'))
                messages.success(request, tr('Вы записаны на приём'))
                return redirect('appointments')
    return render(request, 'clinic/book.html', {'form': form, 'doctor': row, 'schedules': row.schedules.all()})


@login_required
def appointments(request):
    user = request.user
    rows = Appointment.objects.select_related('pet', 'patient', 'doctor__user')
    if not is_admin(user):
        rows = rows.filter(Q(patient=user) | Q(doctor__user=user))
    rows = list(rows)
    for row in rows:
        row.medical_access = can_read_medical(row.pet, user)
        row.can_update = is_admin(user) or row.doctor.user_id == user.pk
        row.can_cancel = row.patient_id == user.pk and row.status in ('pending', 'confirmed')
    return render(request, 'clinic/appointments.html', {'appointments': rows})


@post_action
def cancel_appointment(request, pk):
    row = get_object_or_404(Appointment, pk=pk, patient=request.user)
    if row.status == Appointment.Status.COMPLETED:
        messages.error(request, tr('Нельзя отменить уже завершённый приём.'))
    else:
        row.status = Appointment.Status.CANCELLED
        row.save(update_fields=['status'])
        notify_user(row.doctor.user, Category.HEALTH, 'Приём отменён',
                    f'{row.pet.name} · {timezone.localtime(row.appointment_date):%d.%m.%Y %H:%M}', reverse('appointments'))
        messages.success(request, tr('Запись отменена'))
    return redirect('appointments')


@login_required
def update_appointment(request, pk):
    rows = Appointment.objects.select_related('pet', 'patient', 'doctor__user')
    row = get_object_or_404(rows if is_admin(request.user) else rows.filter(doctor__user=request.user), pk=pk)
    form = DoctorUpdateForm(request.POST or None, instance=row, can_write_notes=can_read_medical(row.pet, request.user))
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            form.save()
            notify_user(row.patient, Category.HEALTH, 'Врач обновил запись', f'{row.pet.name} · {row.get_status_display()}', reverse('appointments'))
        messages.success(request, tr('Приём обновлён'))
        return redirect('appointments')
    intro = '' if 'doctor_notes' in form.fields else 'Заключение можно написать, когда владелец откроет вам медкарту.'
    return form_page(request, form, 'Обновить приём', reverse('appointments'), intro=intro)


# --- Питомцы и медкарты ---

def own_pet(request, pk):
    return get_object_or_404(Pet, pk=pk, owner=request.user)


@login_required
def pets(request):
    rows = medical_pets(Pet.objects.all(), request.user).select_related('owner', 'privacy').prefetch_related(
        'vaccinations', 'appointments').order_by('name', 'pk')
    today, now, cards = timezone.localdate(), timezone.now(), []
    for pet in rows:
        latest = {}
        for item in sorted(pet.vaccinations.all(), key=lambda v: (v.date_given, v.pk)):
            if item.date_given <= today:
                latest[item.vaccine_name] = item
        visits = [a.appointment_date for a in pet.appointments.all() if a.status == 'completed' and a.appointment_date <= now]
        due = any(v.next_due_date and v.next_due_date <= today for v in latest.values())
        cards.append({'pet': pet, 'owned': pet.owner_id == request.user.pk, 'last_visit': max(visits, default=None),
                      'vaccination': 'Пора сделать прививку' if due else 'Прививки отмечены' if latest else 'Нет данных о прививках',
                      'due': due, 'missing': bool(getattr(pet, 'privacy', None) and pet.privacy.missing)})
    return render(request, 'clinic/pets.html', {'cards': cards})


@login_required
def pet_form(request, pk=None):
    row = own_pet(request, pk) if pk else None
    form = PetForm(request.POST or None, request.FILES or None, instance=row)
    if request.method == 'POST' and form.is_valid():
        if not pk:
            form.instance.owner = request.user
        return redirect('pet', form.save().pk)
    return form_page(request, form, 'Редактировать питомца' if pk else 'Добавить питомца', reverse('pets'))


def weight_rows(pet):
    """История веса и разница с прошлым взвешиванием."""
    rows = list(pet.weights.all()[:30])
    for row, older in zip(rows, rows[1:]):
        row.change = row.weight_kg - older.weight_kg
    return rows


@login_required
def pet(request, pk):
    """Медкарта: владелец и пользователи с действующим доступом."""
    row = get_object_or_404(medical_pets(Pet.objects.select_related('owner'), request.user), pk=pk)
    owned = row.owner_id == request.user.pk
    context = {'pet': row, 'owned': owned, 'can_write': can_write_medical(row, request.user), 'weights': weight_rows(row), 'vaccinations': row.vaccinations.all(),
               'appointments': row.appointments.select_related('doctor__user'), 'records': row.medical_records.order_by('-created_at')}
    if owned:
        context.update(privacy=PetPrivacySettings.objects.get_or_create(pet=row)[0], grant_form=GrantForm(owner=request.user),
                       grants=row.access_grants.select_related('user').filter(expires_at__gt=timezone.now()),
                       reports=row.found_reports.order_by('-created_at')[:100])
    return private(render(request, 'clinic/pet.html', context))


@post_action
def delete_pet(request, pk):
    own_pet(request, pk).delete()
    messages.success(request, tr('Запись удалена'))
    return redirect('pets')


@login_required
def portrait(request, pk):
    rows = Pet.objects.filter(Q(pk__in=medical_pets(Pet.objects.all(), request.user)) | Q(appointments__doctor__user=request.user)).distinct()
    row = get_object_or_404(Pet if is_admin(request.user) else rows, pk=pk)
    if not row.photo:
        raise Http404
    return photo_response(row.photo)


def writable_pet(request, pk):
    row = get_object_or_404(medical_pets(Pet.objects.all(), request.user), pk=pk)
    if not can_write_medical(row, request.user):
        raise PermissionDenied
    return row


def tell_owner(pet, user, text):
    if pet.owner_id != user.pk:
        notify_user(pet.owner, Category.HEALTH, 'Врач дополнил медкарту', f'{pet.name} · {text}', reverse('pet', args=[pet.pk]))


@login_required
def vaccination_form(request, pk, item_id=None):
    row = own_pet(request, pk) if item_id else writable_pet(request, pk)
    item = get_object_or_404(row.vaccinations, pk=item_id) if item_id else None
    form = VaccinationForm(request.POST or None, instance=item)
    if request.method == 'POST' and form.is_valid():
        form.instance.pet = row
        tell_owner(row, request.user, form.save().vaccine_name)
        return redirect('pet', pk)
    return form_page(request, form, 'Прививка', reverse('pet', args=[pk]))


@post_action
def delete_vaccination(request, pk, item_id):
    get_object_or_404(own_pet(request, pk).vaccinations, pk=item_id).delete()
    return redirect('pet', pk)


def drop_file(storage, name):
    if name:
        transaction.on_commit(lambda: storage.delete(name), robust=True)


@login_required
def record_form(request, pk, item_id=None):
    row = writable_pet(request, pk)
    # Чужую запись изменить нельзя: заключение врача остаётся таким, как он его написал.
    own = Q(author=request.user) | Q(author=None) if row.owner_id == request.user.pk else Q(author=request.user)
    item = get_object_or_404(row.medical_records.filter(own), pk=item_id) if item_id else None
    old_name = item.document.name if item else ''
    form = RecordForm(request.POST or None, request.FILES or None, instance=item)
    if request.method == 'POST' and form.is_valid():
        form.instance.pet = row
        if not item:
            form.instance.author = request.user
        with transaction.atomic():
            saved = form.save()
            if not item:
                tell_owner(row, request.user, saved.title)
            if old_name and old_name != saved.document.name:
                drop_file(saved.document.storage, old_name)
        return redirect('pet', pk)
    return form_page(request, form, 'Запись в медкарте', reverse('pet', args=[pk]))


@post_action
def delete_record(request, pk, item_id):
    item = get_object_or_404(own_pet(request, pk).medical_records, pk=item_id)
    name, storage = item.document.name, item.document.storage
    with transaction.atomic():
        item.delete()
        drop_file(storage, name)
    return redirect('pet', pk)


@login_required
def document(request, pk, item_id):
    row = get_object_or_404(medical_pets(Pet.objects.all(), request.user), pk=pk)
    item = get_object_or_404(MedicalRecord, pk=item_id, pet=row)
    if not item.document:
        raise Http404
    return private(FileResponse(item.document.open('rb'), as_attachment=True, content_type='application/octet-stream'))


@login_required
def weight_form(request, pk):
    row = writable_pet(request, pk)
    form = WeightForm(request.POST or None, initial={'measured_on': timezone.localdate()})
    if request.method == 'POST' and form.is_valid():
        form.instance.pet = row
        form.save()
        # В анкете питомца всегда последний вес.
        row.weight_kg = row.weights.first().weight_kg
        row.save(update_fields=['weight_kg'])
        return redirect('pet', pk)
    return form_page(request, form, 'Новый вес', reverse('pet', args=[pk]))


@post_action
def delete_weight(request, pk, item_id):
    get_object_or_404(own_pet(request, pk).weights, pk=item_id).delete()
    return redirect('pet', pk)


@login_required
def summary(request, pk):
    """Справка: вся медкарта одним PDF."""
    row = get_object_or_404(medical_pets(Pet.objects.select_related('owner'), request.user), pk=pk)
    day = '%d.%m.%Y'
    about = [('Кличка', row.name), ('Вид', row.get_species_display()), ('Порода', row.breed), ('Пол', row.get_gender_display()),
             ('Возраст, месяцев', row.age_months), ('Вес, кг', row.weight_kg), ('Владелец', row.owner.username)]
    vaccinations = [(v.vaccine_name, f'{v.date_given:{day}}' + (f', следующая {v.next_due_date:{day}}' if v.next_due_date else ''))
                    for v in row.vaccinations.all()]
    records = [(f'{r.get_kind_display()}, {(r.happened_on or r.created_at.date()):{day}}', f'{r.title}\n{r.notes}'.strip())
               for r in row.medical_records.order_by('-created_at')]
    weights = [(f'{w.measured_on:{day}}', f'{w.weight_kg} кг') for w in row.weights.all()[:10]]
    return pdf_response(f'pet-{pk}.pdf', f'Медицинская карта: {row.name}', [
        ('Питомец', about), ('Прививки', vaccinations), ('Записи', records), ('Вес', weights)],
        f'Составлено на сайте {timezone.localtime():{day}}. Это выписка из электронной карты, а не официальный ветеринарный документ.')


@post_action
def add_grant(request, pk):
    row = own_pet(request, pk)
    form = GrantForm(request.POST, owner=request.user)
    if form.is_valid():
        PetAccessGrant.objects.update_or_create(pet=row, user=form.cleaned_data['username'], defaults={
            'expires_at': timezone.now() + timedelta(days=form.cleaned_data['days']), 'can_write': form.cleaned_data['can_write']})
        notify_user(form.cleaned_data['username'], Category.HEALTH, 'Вам открыли медкарту', row.name, reverse('pet', args=[pk]))
        messages.success(request, tr('Доступ открыт'))
    else:
        messages.error(request, next(iter(form.errors.values()))[0])
    return redirect('pet', pk)


@post_action
def revoke_grant(request, pk, item_id):
    get_object_or_404(own_pet(request, pk).access_grants, pk=item_id).delete()
    messages.success(request, tr('Доступ закрыт'))
    return redirect('pet', pk)
