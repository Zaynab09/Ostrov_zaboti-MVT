from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

from aftercare.service import start_followup
from clinic.models import DoctorProfile
from clinic.passport_demo import demo_passport_cards
from core.i18n import tr
from core.images import photo_response
from core.utils import DeletePageMixin, FormPageMixin, OwnerMixin, admin_required, go_back, is_admin, post_action
from notifications.models import Category
from notifications.service import notify_many, notify_user
from volunteers.access import can_manage, managed_shelters, shelter_team
from .forms import (AnimalFilter, AnimalForm, ApplicationForm, LostFoundFilter, LostFoundForm, MapFilter,
                    ReviewForm, ShelterFilter, ShelterForm, SightingForm, SubscriptionForm)
from finder.service import visible_matches
from .geography import DISTRICTS, nearby
from .models import Animal, FosterApplication, HelpPoint, LostFound, MapSubscription, Shelter, Sighting


def matches(query, *values):
    """Поиск без учёта регистра. SQLite не умеет этого для кириллицы."""
    text = ' '.join(str(value or '') for value in values).casefold()
    return all(term in text for term in query.casefold().split())


def saved_ids(user):
    if not user.is_authenticated:
        return set()
    return {int(key) for key in user.saved_animals.values_list('key', flat=True) if key.isascii() and key.isdecimal()}


# --- Животные ---

class AnimalList(ListView):
    template_name = 'animals/animal_list.html'
    context_object_name = 'animals'
    paginate_by = 12
    mine = False

    def get_queryset(self):
        params = self.request.GET
        rows = Animal.objects.select_related('shelter')
        if self.mine:
            rows = rows.filter(added_by=self.request.user)
        if params.get('species') in Animal.Species.values:
            rows = rows.filter(species=params['species'])
        if params.get('status') in Animal.Status.values:
            rows = rows.filter(status=params['status'])
        if params.get('shelter', '').isdecimal():
            rows = rows.filter(shelter_id=params['shelter'])
        if params.get('saved'):
            rows = rows.filter(pk__in=saved_ids(self.request.user))
        rows = rows.order_by({'young': 'age_months', 'old': '-age_months'}.get(params.get('order'), '-created_at'), '-pk')
        if query := params.get('q', '').strip():
            rows = [a for a in rows if matches(query, a.name, a.breed, a.description, a.character)]
        return rows

    def get_context_data(self, **kwargs):
        return super().get_context_data(filter=AnimalFilter(self.request.GET), mine=self.mine, **kwargs)


my_animals = login_required(AnimalList.as_view(mine=True))


def can_edit_animal(user, animal):
    return animal.added_by_id == user.pk or is_admin(user) or bool(animal.shelter_id and can_manage(user, animal.shelter_id))


class AnimalDetail(DetailView):
    template_name = 'animals/animal_detail.html'
    queryset = Animal.objects.select_related('shelter', 'added_by')
    context_object_name = 'animal'

    def get_context_data(self, **kwargs):
        user, animal = self.request.user, self.object
        demo = None
        if animal.added_by.email == 'island-demo@example.invalid' and not animal.added_by.is_active:
            demo = next((card['url'] for card in demo_passport_cards() if card['name'] == animal.name), None)
        return super().get_context_data(
            can_edit=can_edit_animal(user, animal), demo_passport=demo,
            fund=animal.funds.filter(status='active').first(),
            is_saved=animal.pk in saved_ids(user), can_apply=animal.status != Animal.Status.ADOPTED,
            stories=animal.stories.filter(is_approved=True), **kwargs)


class AnimalFormMixin(FormPageMixin):
    model = Animal
    form_class = AnimalForm
    owner_field = 'added_by'
    back = 'animals'

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), 'user': self.request.user}

    def get_success_url(self):
        return reverse('animal', args=[self.object.pk])


class AnimalCreate(AnimalFormMixin, CreateView):
    title = 'Добавить питомца'

    def form_valid(self, form):
        form.instance.added_by = self.request.user
        return super().form_valid(form)


class AnimalEditors:
    """Анкету меняют автор, сотрудники приюта и администратор."""

    def get_queryset(self):
        user = self.request.user
        if is_admin(user):
            return Animal.objects.all()
        own = Q(added_by=user)
        if user.is_authenticated and user.role == 'shelter':
            own |= Q(shelter__in=managed_shelters(user))
        return Animal.objects.filter(own)


class AnimalUpdate(AnimalFormMixin, AnimalEditors, UpdateView):
    title = 'Редактировать анкету'


class AnimalDelete(DeletePageMixin, AnimalEditors, DeleteView):
    model = Animal
    back = 'animals'
    success_url = reverse_lazy('animals')


@post_action
def save_animal(request, pk):
    animal = get_object_or_404(Animal, pk=pk)
    row, created = request.user.saved_animals.get_or_create(key=str(animal.pk))
    if not created:
        row.delete()
    return go_back(request, 'animal', pk)


# --- Заявки ---

@login_required
def apply(request, pk):
    animal = get_object_or_404(Animal, pk=pk)
    form = ApplicationForm(request.POST or None, user=request.user, animal=animal)
    if request.method == 'POST' and form.is_valid():
        form.instance.user, form.instance.animal = request.user, animal
        row = form.save()
        url = reverse('crm-applications', args=[animal.shelter_id]) if animal.shelter_id else reverse('applications')
        notify_many(shelter_team(animal.shelter_id), Category.APPLICATIONS, 'Новая заявка на питомца',
                    f'{animal.name} · {row.get_application_type_display()} · {request.user.username}', url)
        messages.success(request, tr('Заявка отправлена'))
        return redirect('applications')
    return render(request, 'form_page.html', {'form': form, 'title': 'Забрать домой / на передержку', 'intro': animal.name,
                                              'submit': 'Отправить заявку', 'back': reverse('animal', args=[pk])})


@login_required
def applications(request):
    rows = FosterApplication.objects.select_related('animal', 'user')
    if not is_admin(request.user):
        rows = rows.filter(user=request.user)
    return render(request, 'animals/applications.html', {'applications': rows, 'review_form': ReviewForm()})


def pending_application(request, pk):
    return get_object_or_404(FosterApplication, pk=pk, user=request.user, status=FosterApplication.Status.PENDING)


@login_required
def edit_application(request, pk):
    row = pending_application(request, pk)
    form = ApplicationForm(request.POST or None, instance=row, user=request.user, animal=row.animal)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, tr('Заявка сохранена'))
        return redirect('applications')
    return render(request, 'form_page.html', {'form': form, 'title': 'Изменить заявку', 'back': reverse('applications')})


@post_action
def withdraw_application(request, pk):
    pending_application(request, pk).delete()
    messages.success(request, tr('Заявка отозвана'))
    return redirect('applications')


@post_action
def review_application(request, pk):
    """Решение принимает сотрудник приюта, где живёт питомец, или администратор."""
    shelter_id = get_object_or_404(FosterApplication.objects.select_related('animal'), pk=pk).animal.shelter_id
    if not (is_admin(request.user) or (shelter_id and can_manage(request.user, shelter_id))):
        raise PermissionDenied
    form = ReviewForm(request.POST)
    if not form.is_valid():
        messages.error(request, tr('Выберите решение по заявке.'))
        return go_back(request, 'applications')
    with transaction.atomic():
        row = get_object_or_404(FosterApplication.objects.select_for_update(), pk=pk)
        animal = Animal.objects.select_for_update().get(pk=row.animal_id)
        approve = form.cleaned_data['status'] == FosterApplication.Status.APPROVED
        if row.status != FosterApplication.Status.PENDING:
            messages.error(request, tr('Эта заявка уже рассмотрена.'))
            return go_back(request, 'applications')
        if approve and animal.status == Animal.Status.ADOPTED:
            messages.error(request, tr('Это животное уже нашло дом.'))
            return go_back(request, 'applications')
        row.status, row.admin_comment, row.reviewed_at = form.cleaned_data['status'], form.cleaned_data['admin_comment'], timezone.now()
        row.save(update_fields=['status', 'admin_comment', 'reviewed_at'])
        url = reverse('applications')
        if approve:
            adopted = row.application_type == FosterApplication.AppType.ADOPTION
            animal.status = Animal.Status.ADOPTED if adopted else Animal.Status.ON_FOSTER
            animal.save(update_fields=['status'])
            url = reverse('followup', args=[start_followup(row).pk])
        comment = f'\nКомментарий: {row.admin_comment}' if row.admin_comment else ''
        notify_user(row.user, Category.APPLICATIONS, 'Решение по вашей заявке', f'{animal.name} · {row.get_status_display()}{comment}', url)
    messages.success(request, tr('Решение сохранено'))
    return go_back(request, 'applications')


# --- Приюты ---

def shelters(request):
    query = request.GET.get('q', '').strip()
    rows = Shelter.objects.order_by('-created_at').annotate(
        animals_count=Count('animals', filter=~Q(animals__status=Animal.Status.ADOPTED)))
    if query:
        rows = [s for s in rows if matches(query, s.name, s.address, s.description)]
    return render(request, 'animals/shelters.html', {'shelters': rows, 'filter': ShelterFilter(request.GET)})


def shelter(request, pk):
    row = get_object_or_404(Shelter, pk=pk)
    return render(request, 'animals/shelter.html', {
        'shelter': row, 'animals': row.animals.all(), 'funds': row.funds.filter(status='active'), 'can_manage': can_manage(request.user, pk)})


def shelter_form(request, pk=None):
    row = get_object_or_404(Shelter, pk=pk) if pk else None
    form = ShelterForm(request.POST or None, request.FILES or None, instance=row)
    if request.method == 'POST' and form.is_valid():
        return redirect('shelter', form.save().pk)
    return render(request, 'form_page.html', {'form': form, 'title': 'Редактировать приют' if pk else 'Добавить приют',
                                              'back': reverse('shelters')})


shelter_form = admin_required(shelter_form)


@require_POST
@admin_required
def shelter_delete(request, pk):
    from django.db.models import ProtectedError
    try:
        get_object_or_404(Shelter, pk=pk).delete()
        messages.success(request, tr('Запись удалена'))
    except ProtectedError:
        messages.error(request, tr('У приюта есть задания, команды или мероприятия. Удалить его нельзя.'))
        return redirect('shelter', pk)
    return redirect('shelters')


# --- Потеряшки ---

class LostFoundList(ListView):
    template_name = 'animals/lost_found.html'
    context_object_name = 'notices'
    paginate_by = 12
    mine = False

    def get_queryset(self):
        params = self.request.GET
        rows = LostFound.objects.select_related('author')
        if self.mine:
            rows = rows.filter(author=self.request.user)
        if params.get('type') in LostFound.Type.values:
            rows = rows.filter(post_type=params['type'])
        if params.get('species') in Animal.Species.values:
            rows = rows.filter(species=params['species'])
        if params.get('state') in ('open', 'done'):
            rows = rows.filter(is_resolved=params['state'] == 'done')
        if query := params.get('q', '').strip():
            rows = [n for n in rows if matches(query, n.public_title, n.public_description, n.place)]
        return rows

    def get_context_data(self, **kwargs):
        return super().get_context_data(filter=LostFoundFilter(self.request.GET), mine=self.mine, **kwargs)


my_notices = login_required(LostFoundList.as_view(mine=True))


def notice(request, pk):
    row = get_object_or_404(LostFound.objects.select_related('author'), pk=pk)
    owner = request.user.pk == row.author_id
    return render(request, 'animals/notice.html', {
        'notice': row, 'can_edit': owner or is_admin(request.user),
        'matches': visible_matches(row, request.user),
        'sightings': row.sighting_set.select_related('user').order_by('-seen_at') if owner else []})


class NoticeFormMixin(FormPageMixin):
    model = LostFound
    form_class = LostFoundForm
    back = 'lost-found'

    def get_success_url(self):
        return reverse('notice', args=[self.object.pk])


class NoticeCreate(NoticeFormMixin, CreateView):
    title = 'Новое объявление'
    submit = 'Опубликовать'

    def get_initial(self):
        return {'event_date': timezone.localdate(), 'post_type': self.request.GET.get('type') or 'lost'}

    def form_valid(self, form):
        form.instance.author = self.request.user
        return super().form_valid(form)


class NoticeUpdate(NoticeFormMixin, OwnerMixin, UpdateView):
    title = 'Редактировать объявление'


class NoticeDelete(DeletePageMixin, OwnerMixin, DeleteView):
    model = LostFound
    back = 'lost-found'
    success_url = reverse_lazy('lost-found')


@post_action
def resolve_notice(request, pk):
    rows = LostFound.objects.all() if is_admin(request.user) else LostFound.objects.filter(author=request.user)
    row = get_object_or_404(rows, pk=pk)
    row.is_resolved = True
    row.save(update_fields=['is_resolved'])
    messages.success(request, tr('Поиск завершён'))
    return redirect('notice', pk)


@login_required
def add_sighting(request, pk):
    row = get_object_or_404(LostFound, pk=pk, is_resolved=False)
    form = SightingForm(request.POST or None, request.FILES or None, initial={'seen_at': timezone.localtime()})
    if request.method == 'POST' and form.is_valid():
        form.instance.notice, form.instance.user = row, request.user
        with transaction.atomic():
            sighting = form.save()
            notify_user(row.author, Category.NOTICES, 'Новая отметка о вашем питомце',
                        f'{row.title} · {timezone.localtime(sighting.seen_at):%d.%m.%Y %H:%M}\n{sighting.comment}'.strip(),
                        reverse('notice', args=[pk]))
        messages.success(request, tr('Отметка сохранена'))
        return redirect('notice', pk)
    return render(request, 'form_page.html', {'form': form, 'title': 'Я видел(а) этого питомца здесь', 'intro': row.public_title,
                                              'submit': 'Отправить отметку', 'back': reverse('notice', args=[pk])})


# --- Карта ---

LAYERS = (('lost', 'Потеряно', '?', '#a04a36'), ('found', 'Найдено', '♥', '#915743'),
          ('shelter', 'Приюты', '⌂', '#805337'), ('clinic', 'Ветклиники', '✚', '#78433b'),
          ('shop', 'Зоомагазины', '▤', '#985d30'), ('help_point', 'Пункты помощи', '✦', '#6d4939'))
CITY = (38.5598, 68.787)


def map_markers(kinds, district, center):
    looks = {kind: (tr(label), symbol, color) for kind, label, symbol, color in LAYERS}
    result = []

    def add(obj, kind, title, address, phone, url, **extra):
        hidden = isinstance(obj, LostFound)
        label, symbol, color = looks[kind]
        result.append({'kind': kind, 'label': label, 'symbol': symbol, 'color': color, 'title': title,
                       'address': address or '', 'phone': phone or '', 'url': url,
                       'lat': obj.public_latitude if hidden else obj.latitude,
                       'lng': obj.public_longitude if hidden else obj.longitude, **extra})

    def selected(rows, hidden=False):
        return nearby(rows.filter(district=district) if district else rows, center, hidden)

    if kinds & {'lost', 'found'}:
        for n in selected(LostFound.objects.filter(is_resolved=False, post_type__in=kinds & {'lost', 'found'}), True):
            add(n, n.post_type, n.public_title, tr(n.place), n.public_phone, reverse('notice', args=[n.pk]),
                radius=n.approx_radius_m)
    if 'shelter' in kinds:
        for s in selected(Shelter.objects.all()):
            add(s, 'shelter', s.name, s.address, s.phone, reverse('shelter', args=[s.pk]))
    if 'clinic' in kinds:
        for d in selected(DoctorProfile.objects.select_related('user').filter(is_available=True)):
            add(d, 'clinic', d.user.username, d.clinic_address, d.phone, reverse('doctor', args=[d.pk]))
    if kinds & {'shop', 'help_point'}:
        for h in selected(HelpPoint.objects.filter(kind__in=kinds & {'shop', 'help_point'})):
            add(h, h.kind, h.name, h.address, h.phone, '', hours=h.hours)
    return result


def animal_map(request):
    params = request.GET
    known = {kind for kind, *_ in LAYERS}
    kinds = set(params.getlist('kind')) & known or known
    district = params.get('district') if params.get('district') in DISTRICTS else ''
    form = SubscriptionForm(params)
    center = None
    if params.get('radius_km') and form.is_valid():
        data = form.cleaned_data
        center = (data['latitude'], data['longitude'], data['radius_km'])
    markers = map_markers(kinds, district, center)
    latitude, longitude = center[:2] if center else CITY
    filter_form = MapFilter(initial={'district': district, 'radius_km': int(center[2]) if center else '',
                                     'latitude': latitude, 'longitude': longitude})
    return render(request, 'animals/map.html', {
        'layers': LAYERS, 'kinds': kinds, 'filter': filter_form, 'center': center, 'subscription': form,
        'markers': markers, 'map_data': {'markers': markers, 'center': center, 'open': tr('Открыть карточку')}})


@post_action
def subscribe(request):
    form = SubscriptionForm(request.POST)
    if form.is_valid():
        MapSubscription.objects.get_or_create(user=request.user, **form.cleaned_data)
        messages.success(request, tr('Подписка сохранена'))
    else:
        messages.error(request, tr('Сначала выберите центр и радиус на карте.'))
    return go_back(request, 'map')


@post_action
def unsubscribe(request, pk):
    get_object_or_404(MapSubscription, pk=pk, user=request.user).delete()
    messages.success(request, tr('Подписка удалена'))
    return redirect('profile')


@login_required
def sighting_photo(request, pk):
    """Фото встречи видит только автор объявления."""
    row = get_object_or_404(Sighting.objects.exclude(photo=''), pk=pk, notice__author=request.user)
    return photo_response(row.photo)
