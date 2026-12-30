from django import forms
from django.db.models import Q
from django.utils import timezone

from core.forms import CoordinatesMixin, FilterForm, PhotoMixin, SiteForm, SiteModelForm, filter_choices
from core.i18n import tr
from core.utils import is_admin
from volunteers.access import managed_shelters
from .geography import DISTRICTS
from .models import Animal, FosterApplication, LostFound, Shelter, Sighting

PHOTO = forms.FileInput(attrs={'accept': 'image/*'})


class AnimalFilter(FilterForm):
    q = forms.CharField(label='Поиск по имени')
    species = forms.ChoiceField(label='Вид', choices=filter_choices('Все виды', Animal.Species.choices))
    status = forms.ChoiceField(label='Статус', choices=filter_choices('Любой статус', Animal.Status.choices))
    shelter = forms.ModelChoiceField(label='Приют', empty_label='Все приюты', queryset=Shelter.objects.order_by('name'))
    order = forms.ChoiceField(label='Порядок', choices=[('', 'Сначала новые'), ('young', 'Сначала младшие'),
                                                        ('old', 'Сначала старшие')])
    saved = forms.BooleanField(label='Избранные')


class ShelterFilter(FilterForm):
    q = forms.CharField(label='Название, адрес или описание')


class LostFoundFilter(FilterForm):
    q = forms.CharField(label='Район или приметы')
    type = forms.ChoiceField(label='Тип объявления', choices=filter_choices('Потеряны и найдены', LostFound.Type.choices))
    species = forms.ChoiceField(label='Вид', choices=filter_choices('Все виды', Animal.Species.choices))
    state = forms.ChoiceField(label='Статус', choices=[('', 'Любой статус'), ('open', 'Ещё ищут'), ('done', 'Поиск завершён')])


class MapFilter(FilterForm):
    district = forms.ChoiceField(label='Район', choices=filter_choices('Все районы', [(d, d) for d in DISTRICTS]))
    radius_km = forms.ChoiceField(label='Радиус поиска', choices=[('', 'Весь город'), (1, '1 км'), (3, '3 км'), (5, '5 км'),
                                                                  (10, '10 км')])
    latitude = forms.FloatField(widget=forms.HiddenInput)
    longitude = forms.FloatField(widget=forms.HiddenInput)


class AnimalForm(PhotoMixin, SiteModelForm):
    class Meta:
        model = Animal
        fields = ('name', 'species', 'breed', 'gender', 'age_months', 'description', 'character', 'health_status',
                  'is_vaccinated', 'is_sterilized', 'status', 'shelter', 'photo', 'is_popular')
        labels = {'name': 'Кличка', 'species': 'Вид', 'breed': 'Порода', 'gender': 'Пол', 'age_months': 'Возраст в месяцах',
                  'description': 'О питомце', 'character': 'Характер', 'health_status': 'Здоровье',
                  'is_vaccinated': 'Привит', 'is_sterilized': 'Стерилизован', 'status': 'Статус', 'shelter': 'Приют',
                  'photo': 'Фотография', 'is_popular': 'Показывать на главной'}
        widgets = {'photo': PHOTO}

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        if not is_admin(user):
            del self.fields['is_popular']
            # Чужой приют выбрать нельзя: его сотрудники сами добавляют подопечных.
            allowed = Q(pk__in=managed_shelters(user)) | Q(pk=self.instance.shelter_id)
            self.fields['shelter'].queryset = Shelter.objects.filter(allowed)
            if not self.fields['shelter'].queryset.exists():
                del self.fields['shelter']


class ApplicationForm(SiteModelForm):
    class Meta:
        model = FosterApplication
        fields = ('application_type', 'phone', 'address', 'experience', 'duration_days')
        labels = {'application_type': 'Как хотите помочь', 'phone': 'Телефон', 'address': 'Адрес',
                  'experience': 'Опыт ухода', 'duration_days': 'Срок передержки в днях'}
        widgets = {'address': forms.TextInput()}

    def __init__(self, *args, user=None, animal=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user, self.animal = user, animal
        self.fields['duration_days'].required = False

    def clean(self):
        data = super().clean()
        if self.animal.status == Animal.Status.ADOPTED:
            raise forms.ValidationError(tr('Это животное уже нашло дом.'))
        waiting = FosterApplication.objects.filter(user=self.user, animal=self.animal, status=FosterApplication.Status.PENDING)
        if waiting.exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError(tr('Вы уже подали заявку на этого питомца, она на рассмотрении.'))
        if data.get('application_type') == FosterApplication.AppType.FOSTER:
            if not data.get('duration_days'):
                self.add_error('duration_days', tr('Для временной передержки укажите срок (минимум 1 день).'))
        elif not data.get('duration_days'):
            data['duration_days'] = 14
        return data


class ReviewForm(SiteForm):
    status = forms.ChoiceField(label='Решение', choices=[('approved', 'Одобрить'), ('rejected', 'Отклонить')])
    admin_comment = forms.CharField(label='Комментарий', required=False, widget=forms.Textarea)


class ShelterForm(CoordinatesMixin, PhotoMixin, SiteModelForm):
    class Meta:
        model = Shelter
        fields = ('name', 'description', 'address', 'phone', 'email', 'capacity', 'photo', 'district', 'latitude', 'longitude')
        labels = {'name': 'Название', 'description': 'Описание', 'address': 'Адрес', 'phone': 'Телефон',
                  'email': 'Электронная почта', 'capacity': 'Всего мест', 'photo': 'Фотография', 'district': 'Район', 'latitude': 'Широта',
                  'longitude': 'Долгота'}
        widgets = {'photo': PHOTO}


class LostFoundForm(CoordinatesMixin, PhotoMixin, SiteModelForm):
    class Meta:
        model = LostFound
        fields = ('post_type', 'title', 'species', 'description', 'event_date', 'contact_phone', 'show_phone', 'photo', 'location',
                  'district', 'approx_radius_m', 'latitude', 'longitude')
        labels = {'post_type': 'Тип объявления', 'title': 'Заголовок', 'species': 'Вид', 'description': 'Описание',
                  'event_date': 'Дата', 'contact_phone': 'Телефон', 'show_phone': 'Показывать телефон всем', 'photo': 'Фотография', 'location': 'Место',
                  'district': 'Район', 'approx_radius_m': 'Радиус поиска, м', 'latitude': 'Широта', 'longitude': 'Долгота'}
        help_texts = {'show_phone': 'Без отметки вам будут писать через сообщения на сайте.', 'location': 'Точный адрес увидите только вы. В объявлении будет район.',
                      'latitude': 'На карте покажем примерный круг, а не точную точку.'}
        widgets = {'photo': PHOTO}

    def clean_event_date(self):
        value = self.cleaned_data['event_date']
        if value > timezone.localdate():
            raise forms.ValidationError(tr('Дата пропажи или находки не может быть в будущем.'))
        return value


class SightingForm(CoordinatesMixin, PhotoMixin, SiteModelForm):
    class Meta:
        model = Sighting
        fields = ('seen_at', 'comment', 'photo', 'latitude', 'longitude')
        labels = {'seen_at': 'Когда вы видели питомца?', 'comment': 'Комментарий', 'photo': 'Фотография',
                  'latitude': 'Широта', 'longitude': 'Долгота'}
        widgets = {'photo': PHOTO}

    latitude = forms.FloatField(label='Широта', min_value=-90, max_value=90)
    longitude = forms.FloatField(label='Долгота', min_value=-180, max_value=180)

    def clean_seen_at(self):
        value = self.cleaned_data['seen_at']
        if value > timezone.now():
            raise forms.ValidationError(tr('Время наблюдения не может быть в будущем.'))
        return value


class SubscriptionForm(CoordinatesMixin, forms.Form):
    latitude = forms.FloatField(min_value=-90, max_value=90)
    longitude = forms.FloatField(min_value=-180, max_value=180)
    radius_km = forms.TypedChoiceField(choices=[(n, n) for n in (1, 3, 5, 10)], coerce=float)
