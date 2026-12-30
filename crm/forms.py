from django import forms

from accounts.models import User
from animals.models import Animal, Shelter
from core.forms import DocumentMixin, PhotoMixin, SiteForm, SiteModelForm
from core.i18n import tr
from volunteers.models import ShelterStaff
from .models import AnimalDocument, FinanceEntry, Intake, Supply

PHOTO = forms.FileInput(attrs={'accept': 'image/*'})


class ShelterCardForm(PhotoMixin, SiteModelForm):
    class Meta:
        model = Shelter
        fields = ('description', 'phone', 'email', 'capacity', 'photo')
        labels = {'description': 'Описание', 'phone': 'Телефон', 'email': 'Электронная почта', 'capacity': 'Всего мест', 'photo': 'Фотография'}
        widgets = {'photo': PHOTO}


class SupplyForm(SiteModelForm):
    class Meta:
        model = Supply
        fields = ('kind', 'name', 'unit', 'quantity', 'minimum', 'expires_on')
        labels = {'kind': 'Вид', 'name': 'Название', 'unit': 'Единица', 'quantity': 'Сколько есть', 'minimum': 'Предупредить, когда останется',
                  'expires_on': 'Годен до'}


class SupplyMoveForm(SiteForm):
    change = forms.DecimalField(label='Изменение', max_digits=9, decimal_places=2, help_text='Приход со знаком плюс, расход со знаком минус.')
    comment = forms.CharField(label='Причина', max_length=200, required=False)


class IntakeForm(PhotoMixin, SiteModelForm):
    name = forms.CharField(label='Кличка', max_length=100)
    species = forms.ChoiceField(label='Вид', choices=Animal.Species.choices)
    age_months = forms.IntegerField(label='Возраст в месяцах', min_value=0, max_value=600, initial=12)
    description = forms.CharField(label='О питомце', widget=forms.Textarea)
    photo = forms.ImageField(label='Фотография', required=False, widget=PHOTO)
    field_order = ('name', 'species', 'age_months', 'description', 'photo', 'source', 'arrived_on', 'condition')

    class Meta:
        model = Intake
        fields = ('source', 'arrived_on', 'condition')
        labels = {'source': 'Откуда', 'arrived_on': 'Дата поступления', 'condition': 'Состояние при поступлении'}


class DocumentForm(DocumentMixin, SiteModelForm):
    class Meta:
        model = AnimalDocument
        fields = ('kind', 'title', 'text', 'day', 'document')
        labels = {'kind': 'Вид', 'title': 'Название', 'text': 'Заметка', 'day': 'Дата', 'document': 'Файл PDF, JPG или PNG'}
        widgets = {'document': forms.FileInput(attrs={'accept': '.pdf,.jpg,.jpeg,.png'})}


class FinanceForm(SiteModelForm):
    class Meta:
        model = FinanceEntry
        fields = ('kind', 'category', 'amount', 'day', 'comment')
        labels = {'kind': 'Вид', 'category': 'Статья', 'amount': 'Сумма, сомони', 'day': 'Дата', 'comment': 'Комментарий'}


class StaffForm(SiteForm):
    username = forms.CharField(label='Имя пользователя', max_length=150)
    position = forms.ChoiceField(label='Должность', choices=ShelterStaff.Position.choices, initial='employee')

    def clean_username(self):
        user = User.objects.filter(username=self.cleaned_data['username'], is_active=True).first()
        if user is None:
            raise forms.ValidationError(tr('Такого пользователя нет.'))
        if user.role not in (User.Role.USER, User.Role.SHELTER):
            raise forms.ValidationError(tr('У этого пользователя уже есть другая роль. Обратитесь к администратору.'))
        return user
