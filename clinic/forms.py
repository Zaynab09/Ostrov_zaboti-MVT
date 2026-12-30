from datetime import timedelta

from django import forms
from django.contrib.auth import get_user_model
from django.utils import timezone

from core.forms import CoordinatesMixin, FilterForm, PhotoMixin, SiteForm, SiteModelForm, clean_document
from core.i18n import tr
from .models import (Appointment, DoctorProfile, DoctorReview, DoctorSchedule, FoundReport, MedicalRecord, Pet,
                     PetPrivacySettings, Vaccination, WeightRecord)

PHOTO = forms.FileInput(attrs={'accept': 'image/*'})


class DoctorFilter(FilterForm):
    q = forms.CharField(label='Имя или специализация')
    order = forms.ChoiceField(label='Порядок', choices=[('', 'По умолчанию'), ('price', 'Сначала дешевле'),
                                                        ('-price', 'Сначала дороже'), ('experience', 'По стажу')])
    home_visit = forms.BooleanField(label='Выезд на дом')


class PetForm(PhotoMixin, SiteModelForm):
    class Meta:
        model = Pet
        fields = ('name', 'species', 'breed', 'gender', 'age_months', 'weight_kg', 'photo')
        labels = {'name': 'Кличка', 'species': 'Вид', 'breed': 'Порода', 'gender': 'Пол', 'age_months': 'Возраст в месяцах',
                  'weight_kg': 'Вес в кг', 'photo': 'Фото питомца'}
        widgets = {'photo': PHOTO}

    def clean_weight_kg(self):
        value = self.cleaned_data['weight_kg']
        if value is not None and value <= 0:
            raise forms.ValidationError(tr('Вес должен быть больше 0.'))
        return value


class VaccinationForm(SiteModelForm):
    class Meta:
        model = Vaccination
        fields = ('vaccine_name', 'date_given', 'next_due_date', 'notes')
        labels = {'vaccine_name': 'Название вакцины', 'date_given': 'Дата прививки', 'next_due_date': 'Следующая прививка',
                  'notes': 'Заметка'}

    def clean(self):
        data = super().clean()
        given, due = data.get('date_given'), data.get('next_due_date')
        if given and due and due <= given:
            self.add_error('next_due_date', tr('Дата следующей прививки должна быть позже даты текущей.'))
        return data


class DoctorForm(CoordinatesMixin, PhotoMixin, SiteModelForm):
    class Meta:
        model = DoctorProfile
        fields = ('specialization', 'experience_years', 'consultation_price', 'bio', 'photo', 'is_available', 'home_visit',
                  'phone', 'clinic_address', 'district', 'latitude', 'longitude')
        labels = {'specialization': 'Специализация', 'experience_years': 'Стаж, лет', 'consultation_price': 'Стоимость приёма',
                  'bio': 'О себе', 'photo': 'Фотография', 'is_available': 'Веду приём', 'home_visit': 'Выезд на дом',
                  'phone': 'Телефон', 'clinic_address': 'Адрес клиники', 'district': 'Район', 'latitude': 'Широта',
                  'longitude': 'Долгота'}
        widgets = {'photo': PHOTO}

    def clean_consultation_price(self):
        value = self.cleaned_data['consultation_price']
        if value <= 0:
            raise forms.ValidationError(tr('Стоимость консультации должна быть больше 0.'))
        return value


class ScheduleForm(SiteForm):
    day_of_week = forms.TypedChoiceField(label='День недели', choices=DoctorSchedule.Weekday.choices, coerce=int)
    start_time = forms.TimeField(label='Начало')
    end_time = forms.TimeField(label='Конец')

    def clean(self):
        data = super().clean()
        if data.get('start_time') and data.get('end_time') and data['start_time'] >= data['end_time']:
            raise forms.ValidationError(tr('Время начала приёма должно быть раньше времени окончания.'))
        return data


class DoctorReviewForm(SiteModelForm):
    rating = forms.TypedChoiceField(label='Оценка', choices=[(n, '★' * n) for n in range(5, 0, -1)], coerce=int)

    class Meta:
        model = DoctorReview
        fields = ('rating', 'comment')
        labels = {'comment': 'Отзыв'}


class AppointmentForm(SiteModelForm):
    class Meta:
        model = Appointment
        fields = ('pet', 'appointment_date', 'complaint')
        labels = {'pet': 'Питомец', 'appointment_date': 'Дата и время', 'complaint': 'Что беспокоит'}

    def __init__(self, *args, user, doctor, **kwargs):
        super().__init__(*args, **kwargs)
        self.doctor = doctor
        self.fields['pet'].queryset = Pet.objects.filter(owner=user)
        self.fields['pet'].label_from_instance = lambda pet: pet.name

    def clean_appointment_date(self):
        moment = self.cleaned_data['appointment_date']
        if moment <= timezone.now():
            raise forms.ValidationError(tr('Нельзя записаться на приём в прошлом.'))
        if not self.doctor.is_available:
            raise forms.ValidationError(tr('Этот врач сейчас временно не ведёт приём.'))
        local = timezone.localtime(moment)
        schedule = self.doctor.schedules.filter(day_of_week=local.weekday()).first()
        if not schedule:
            raise forms.ValidationError(tr('Врач не принимает в этот день недели.'))
        if not schedule.start_time <= local.time() <= schedule.end_time:
            raise forms.ValidationError(f"{tr('В этот день врач принимает')} {schedule.start_time:%H:%M}–{schedule.end_time:%H:%M}.")
        gap = timedelta(minutes=29)
        if self.doctor.appointments.filter(
            appointment_date__range=(moment - gap, moment + gap),
            status__in=[Appointment.Status.PENDING, Appointment.Status.CONFIRMED],
        ).exists():
            raise forms.ValidationError(tr('Это время у врача уже занято другим пациентом. Выберите другое время.'))
        return moment


class DoctorUpdateForm(SiteModelForm):
    class Meta:
        model = Appointment
        fields = ('status', 'doctor_notes')
        labels = {'status': 'Статус', 'doctor_notes': 'Заключение врача'}

    def __init__(self, *args, can_write_notes, **kwargs):
        super().__init__(*args, **kwargs)
        if not can_write_notes:
            del self.fields['doctor_notes']


class PrivacyForm(SiteModelForm):
    class Meta:
        model = PetPrivacySettings
        exclude = ('id', 'pet')
        labels = {'published': 'Опубликовать карточку по QR', 'show_photo': 'Показывать фото',
                  'show_details': 'Показывать вид, породу и приметы', 'identifying_marks': 'Приметы',
                  'microchip': 'Номер микрочипа', 'show_microchip': 'Показывать номер микрочипа', 'phone': 'Телефон',
                  'show_phone': 'Показывать телефон', 'accept_reports': 'Принимать сообщения от нашедших',
                  'missing': 'Питомец пропал', 'missing_since': 'Дата пропажи', 'missing_area': 'Район пропажи',
                  'missing_comment': 'Комментарий о пропаже', 'reward': 'Вознаграждение'}

    def clean(self):
        data = super().clean()
        if data.get('missing') and not (data.get('missing_since') and data.get('missing_area')):
            raise forms.ValidationError(tr('Укажите дату пропажи и район.'))
        if data.get('missing_since') and data['missing_since'] > timezone.localdate():
            self.add_error('missing_since', tr('Дата пропажи должна быть не позже сегодняшней.'))
        if data.get('show_phone') and not data.get('phone'):
            self.add_error('phone', tr('Укажите телефон для публичной карточки.'))
        return data


class RecordForm(SiteModelForm):
    class Meta:
        model = MedicalRecord
        fields = ('kind', 'title', 'happened_on', 'notes', 'document', 'remind_on')
        labels = {'kind': 'Тип записи', 'title': 'Название', 'happened_on': 'Дата', 'notes': 'Заметка', 'document': 'Файл до 5 МБ',
                  'remind_on': 'Напомнить'}
        help_texts = {'document': 'PDF, JPG или PNG', 'remind_on': 'В этот день придёт уведомление.'}
        widgets = {'document': forms.FileInput(attrs={'accept': '.pdf,.jpg,.jpeg,.png'})}

    def clean_document(self):
        return clean_document(self.cleaned_data.get('document'))


class WeightForm(SiteModelForm):
    class Meta:
        model = WeightRecord
        fields = ('weight_kg', 'measured_on')
        labels = {'weight_kg': 'Вес в кг', 'measured_on': 'Дата'}

    def clean_measured_on(self):
        value = self.cleaned_data['measured_on']
        if value > timezone.localdate():
            raise forms.ValidationError(tr('Дата не может быть в будущем.'))
        return value


class GrantForm(SiteForm):
    username = forms.CharField(label='Имя пользователя', max_length=150)
    days = forms.IntegerField(label='Срок доступа, дней', min_value=1, max_value=90, initial=7)
    can_write = forms.BooleanField(label='Врач может добавлять записи', required=False)

    def __init__(self, *args, owner=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner

    def clean_username(self):
        user = get_user_model().objects.filter(username=self.cleaned_data['username'], is_active=True).exclude(pk=self.owner.pk).first()
        if not user:
            raise forms.ValidationError(tr('Укажите имя другого зарегистрированного пользователя.'))
        return user

    def clean(self):
        data = super().clean()
        if data.get('can_write') and data.get('username') and data['username'].role != 'doctor':
            self.add_error('can_write', tr('Добавлять записи может только врач.'))
        return data


class FoundReportForm(SiteModelForm):
    latitude = forms.DecimalField(max_digits=9, decimal_places=6, min_value=-90, max_value=90, required=False, widget=forms.HiddenInput)
    longitude = forms.DecimalField(max_digits=9, decimal_places=6, min_value=-180, max_value=180, required=False, widget=forms.HiddenInput)
    consent = forms.BooleanField(label='Передать владельцу моё местоположение', required=False)

    class Meta:
        model = FoundReport
        fields = ('message', 'phone', 'consent', 'latitude', 'longitude')
        labels = {'message': 'Сообщение', 'phone': 'Ваш телефон'}

    def clean(self):
        data = super().clean()
        if not data.get('consent') or data.get('latitude') is None or data.get('longitude') is None:
            data['latitude'] = data['longitude'] = None
        if not (data.get('message') or data.get('phone') or data['latitude'] is not None):
            raise forms.ValidationError(tr('Оставьте сообщение, телефон или геолокацию.'))
        return data
