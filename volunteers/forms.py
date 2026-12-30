import re
from datetime import time

from django import forms

from animals.models import Animal, Shelter
from core.forms import FilterForm, SiteForm, SiteModelForm, filter_choices
from core.i18n import tr
from core.utils import is_admin
from .access import managed_shelters
from .models import Event, FosterOffer, Task, Team, VolunteerProfile

DAYS = ('Понедельник', 'Вторник', 'Среда', 'Четверг', 'Пятница', 'Суббота', 'Воскресенье')
SLOT = re.compile(r'(\d{1,2}):(\d{2})\s*[-–—]\s*(\d{1,2}):(\d{2})')


class TaskFilter(FilterForm):
    district = forms.CharField(label='Район')
    kind = forms.ChoiceField(label='Вид помощи', choices=filter_choices('Любая помощь', Task.Kind.choices))
    urgency = forms.ChoiceField(label='Срочность', choices=filter_choices('Любая срочность', Task.Urgency.choices))
    status = forms.ChoiceField(label='Статус', choices=filter_choices('Любой статус', Task.Status.choices))


class HistoryFilter(FilterForm):
    shelter = forms.ModelChoiceField(label='Приют', empty_label='Все приюты', queryset=Shelter.objects.order_by('name'))


class VolunteerProfileForm(SiteModelForm):
    skills = forms.MultipleChoiceField(label='Навыки', choices=VolunteerProfile.Skill.choices, required=False,
                                       widget=forms.CheckboxSelectMultiple)
    districts = forms.CharField(label='Районы', required=False, help_text='Через запятую, например: Сино, Фирдавси')

    class Meta:
        model = VolunteerProfile
        fields = ('bio', 'skills', 'districts', 'has_car', 'has_carrier')
        labels = {'bio': 'О себе', 'has_car': 'Есть автомобиль', 'has_carrier': 'Есть переноска'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.initial['districts'] = ', '.join(self.instance.districts)
        for number, day in enumerate(DAYS):
            slots = [s for s in self.instance.availability or [] if s['weekday'] == number]
            self.fields[f'day_{number}'] = forms.CharField(
                label=tr(day), required=False, initial=', '.join(f"{s['start']}–{s['end']}" for s in slots),
                widget=forms.TextInput(attrs={'placeholder': '09:00–12:00, 15:00–18:00'}))

    def clean_skills(self):
        return list(self.cleaned_data['skills'])

    def clean_districts(self):
        names = [name.strip() for name in self.cleaned_data['districts'].split(',') if name.strip()]
        if len(names) > 20 or any(len(name) > 100 for name in names):
            raise forms.ValidationError(tr('Укажите не больше 20 районов.'))
        return list(dict.fromkeys(names))

    def clean(self):
        data, result = super().clean(), []
        for number in range(7):
            slots = []
            for part in filter(None, (p.strip() for p in data.get(f'day_{number}', '').split(','))):
                match = SLOT.fullmatch(part)
                try:
                    a, b, c, d = map(int, match.groups())
                    start, end = time(a, b), time(c, d)
                except (AttributeError, ValueError):
                    self.add_error(f'day_{number}', tr('Напишите время так: 09:00–12:00'))
                    break
                if start >= end:
                    self.add_error(f'day_{number}', tr('Конец интервала должен быть позже начала.'))
                    break
                slots.append((start, end))
            slots.sort()
            if any(left[1] > right[0] for left, right in zip(slots, slots[1:])):
                self.add_error(f'day_{number}', tr('Интервалы в одном дне не должны пересекаться.'))
            result += [{'weekday': number, 'start': f'{s:%H:%M}', 'end': f'{e:%H:%M}'} for s, e in slots]
        self.instance.availability = result
        return data


class FosterOfferForm(SiteModelForm):
    available_places = forms.IntegerField(label='Свободных мест', min_value=1, max_value=100)

    class Meta:
        model = FosterOffer
        fields = ('district', 'conditions', 'starts_on', 'ends_on', 'available_places', 'active')
        labels = {'district': 'Район', 'conditions': 'Условия', 'starts_on': 'С какого дня', 'ends_on': 'По какой день',
                  'active': 'Предложение действует'}

    def clean(self):
        data = super().clean()
        if data.get('starts_on') and data.get('ends_on') and data['ends_on'] < data['starts_on']:
            self.add_error('ends_on', tr('Укажите дату не раньше начала передержки.'))
        return data


class ShelterResourceForm(SiteModelForm):
    """Сотрудник создаёт записи только для своих приютов."""

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.shelters = Shelter.objects.all() if is_admin(user) else Shelter.objects.filter(pk__in=managed_shelters(user))
        self.fields['shelter'].queryset = self.shelters


class TaskForm(ShelterResourceForm):
    foster_places = forms.IntegerField(label='Мест для передержки', min_value=1, max_value=100, required=False)

    class Meta:
        model = Task
        fields = ('shelter', 'animal', 'title', 'kind', 'description', 'urgency', 'district', 'starts_at', 'ends_at',
                  'pickup', 'dropoff', 'requires_car', 'requires_carrier', 'foster_conditions', 'foster_places')
        labels = {'shelter': 'Приют', 'animal': 'Питомец', 'title': 'Название', 'kind': 'Вид помощи', 'description': 'Описание',
                  'urgency': 'Срочность', 'district': 'Район', 'starts_at': 'Начало', 'ends_at': 'Конец',
                  'pickup': 'Откуда (для перевозки)', 'dropoff': 'Куда (для перевозки)', 'requires_car': 'Нужен автомобиль',
                  'requires_carrier': 'Нужна переноска', 'foster_conditions': 'Условия передержки'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['animal'].queryset = Animal.objects.filter(shelter__in=self.shelters)

    def clean(self):
        data = super().clean()
        if data.get('animal') and data['animal'].shelter_id != getattr(data.get('shelter'), 'pk', None):
            self.add_error('animal', tr('Выберите животное этого приюта.'))
        start, end, kind = data.get('starts_at'), data.get('ends_at'), data.get('kind')
        if start and end and end <= start:
            self.add_error('ends_at', tr('Укажите время позже начала задания.'))
        if kind == Task.Kind.TRANSPORT:
            if not data.get('pickup') or not data.get('dropoff'):
                raise forms.ValidationError(tr('Для перевозки укажите обе точки маршрута.'))
        elif any(data.get(key) for key in ('pickup', 'dropoff', 'requires_car', 'requires_carrier')):
            raise forms.ValidationError(tr('Маршрут и требования к транспорту доступны для перевозки.'))
        if kind == Task.Kind.FOSTER:
            if not end or not data.get('foster_conditions') or not data.get('foster_places'):
                raise forms.ValidationError(tr('Для передержки укажите срок, условия и количество мест.'))
        elif any(data.get(key) for key in ('foster_conditions', 'foster_places')):
            raise forms.ValidationError(tr('Условия и места применимы к передержке.'))
        return data


class TeamForm(ShelterResourceForm):
    class Meta:
        model = Team
        fields = ('shelter', 'name', 'district', 'description')
        labels = {'shelter': 'Приют', 'name': 'Название', 'district': 'Район', 'description': 'Описание'}


class EventForm(ShelterResourceForm):
    capacity = forms.IntegerField(label='Количество мест', min_value=1, max_value=32767)

    class Meta:
        model = Event
        fields = ('shelter', 'team', 'title', 'description', 'district', 'location', 'starts_at', 'ends_at', 'capacity')
        labels = {'shelter': 'Приют', 'team': 'Команда', 'title': 'Название', 'description': 'Описание', 'district': 'Район',
                  'location': 'Место', 'starts_at': 'Начало', 'ends_at': 'Конец'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['team'].queryset = Team.objects.filter(shelter__in=self.shelters)
        self.fields['team'].label_from_instance = lambda team: f'{team.name} · {team.district}'

    def clean(self):
        data = super().clean()
        if data.get('starts_at') and data.get('ends_at') and data['ends_at'] <= data['starts_at']:
            self.add_error('ends_at', tr('Мероприятие должно закончиться позже начала.'))
        if data.get('team') and data['team'].shelter_id != getattr(data.get('shelter'), 'pk', None):
            self.add_error('team', tr('Команда должна принадлежать этому приюту.'))
        return data


class ApplyForm(SiteForm):
    message = forms.CharField(label='Сообщение приюту', max_length=1500, required=False, widget=forms.Textarea)
