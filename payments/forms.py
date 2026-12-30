from decimal import Decimal

from django import forms

from animals.models import Animal, Shelter
from core.forms import DocumentMixin, FilterForm, PhotoMixin, SiteForm, SiteModelForm, clean_document, filter_choices
from core.i18n import tr
from core.utils import is_admin
from volunteers.access import managed_shelters
from .models import Fund, FundReport, RecurringDonation

PHOTO = forms.FileInput(attrs={'accept': 'image/*'})
DOCUMENT = forms.FileInput(attrs={'accept': '.pdf,.jpg,.jpeg,.png'})


class FundFilter(FilterForm):
    kind = forms.ChoiceField(label='На что', choices=filter_choices('Все сборы', Fund.Kind.choices))
    status = forms.ChoiceField(label='Статус', choices=[('', 'Идёт сбор'), ('closed', 'Сбор завершён')])


class FundForm(PhotoMixin, SiteModelForm):
    class Meta:
        model = Fund
        fields = ('title', 'kind', 'description', 'animal', 'shelter', 'goal', 'photo', 'proof')
        labels = {'title': 'Название', 'kind': 'На что', 'description': 'Зачем нужны деньги', 'animal': 'Питомец', 'shelter': 'Приют',
                  'goal': 'Цель, сомони', 'photo': 'Фотография', 'proof': 'Подтверждение: счёт или заключение врача'}
        help_texts = {'proof': 'PDF, JPG или PNG. Документ увидит только администратор.'}
        widgets = {'photo': PHOTO, 'proof': DOCUMENT}

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        admin = is_admin(user)
        shelters = Shelter.objects.all() if admin else Shelter.objects.filter(pk__in=managed_shelters(user))
        animals = Animal.objects.all() if admin else Animal.objects.filter(added_by=user) | Animal.objects.filter(shelter__in=shelters)
        self.fields['shelter'].queryset, self.fields['animal'].queryset = shelters, animals.distinct()
        self.fields['animal'].label_from_instance = lambda animal: animal.name

    def clean_proof(self):
        return clean_document(self.cleaned_data.get('proof'))

    def clean(self):
        data = super().clean()
        if data.get('kind') == Fund.Kind.SHELTER and not data.get('shelter'):
            self.add_error('shelter', tr('Выберите приют, для которого открывается сбор.'))
        if data.get('kind') == Fund.Kind.TREATMENT and not data.get('animal'):
            self.add_error('animal', tr('Выберите питомца, которому нужна помощь.'))
        return data


class DonateForm(SiteForm):
    amount = forms.DecimalField(label='Сумма, сомони', min_value=Decimal('1'), max_value=Decimal('100000'), max_digits=10, decimal_places=2,
                                initial=50)
    repeat = forms.ChoiceField(label='Повторять', required=False, choices=[('', 'Один раз'), *RecurringDonation.Interval.choices])
    hide_name = forms.BooleanField(label='Не показывать моё имя', required=False)

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        if not user.is_authenticated:
            del self.fields['repeat'], self.fields['hide_name']
        else:
            self.fields['repeat'].choices = [('', tr('Один раз')), *[(v, tr(t)) for v, t in RecurringDonation.Interval.choices]]


class ReportForm(DocumentMixin, PhotoMixin, SiteModelForm):
    class Meta:
        model = FundReport
        fields = ('title', 'text', 'amount', 'document', 'photo')
        labels = {'title': 'Название', 'text': 'Что сделано', 'amount': 'Потрачено, сомони', 'document': 'Чек или счёт', 'photo': 'Фотография'}
        help_texts = {'document': 'Его увидят все. Закройте личные данные перед загрузкой.'}
        widgets = {'photo': PHOTO, 'document': DOCUMENT}


class FundReviewForm(SiteForm):
    decision = forms.ChoiceField(label='Решение', choices=[('active', 'Открыть сбор'), ('rejected', 'Отклонить')])
    comment = forms.CharField(label='Комментарий', required=False, max_length=1000, widget=forms.Textarea)


class RefundForm(SiteForm):
    reason = forms.CharField(label='Почему нужен возврат', max_length=1000, widget=forms.Textarea)
