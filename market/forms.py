from django import forms

from animals.models import Shelter
from core.forms import FilterForm, SiteForm, SiteModelForm, clean_photo
from core.i18n import tr
from .models import Category, GiftCard, Order, Product, PromoCode, RegularDelivery, Review


class ProductFilter(FilterForm):
    category = forms.CharField(widget=forms.HiddenInput)
    q = forms.CharField(label='Найти товар')
    min_price = forms.DecimalField(label='Цена от', min_value=0)
    max_price = forms.DecimalField(label='Цена до', min_value=0)
    order = forms.ChoiceField(label='Порядок', choices=[('', 'Сначала новые'), ('price', 'Сначала дешевле'),
                                                        ('-price', 'Сначала дороже')])


class ProductForm(SiteModelForm):
    class Meta:
        model = Product
        fields = ('title', 'category', 'price', 'description', 'image', 'stock', 'is_active')
        labels = {'title': 'Название', 'category': 'Категория', 'price': 'Цена', 'description': 'Описание',
                  'image': 'Фотография', 'stock': 'Остаток на складе', 'is_active': 'В продаже'}
        help_texts = {'stock': 'Оставьте пустым, если остаток считать не нужно.'}
        widgets = {'image': forms.FileInput(attrs={'accept': 'image/*'})}

    def clean_price(self):
        value = self.cleaned_data['price']
        if value <= 0:
            raise forms.ValidationError(tr('Цена товара должна быть больше 0.'))
        return value

    def clean_image(self):
        return clean_photo(self.cleaned_data.get('image'))


class CategoryForm(SiteModelForm):
    class Meta:
        model = Category
        fields = ('name', 'description')
        labels = {'name': 'Название', 'description': 'Описание'}


class ProductReviewForm(SiteModelForm):
    rating = forms.TypedChoiceField(label='Оценка', choices=[(n, '★' * n) for n in range(5, 0, -1)], coerce=int)

    class Meta:
        model = Review
        fields = ('rating', 'comment')
        labels = {'comment': 'Отзыв'}


class QuantityForm(forms.Form):
    quantity = forms.IntegerField(min_value=0, max_value=1000)


class CheckoutForm(SiteModelForm):
    promo_code = forms.CharField(label='Промокод', required=False, max_length=30)
    gift_code = forms.CharField(label='Код подарочного сертификата', required=False, max_length=20)
    use_points = forms.BooleanField(label='Списать баллы', required=False)

    class Meta:
        model = Order
        fields = ('shelter', 'phone', 'address', 'payment_method')
        labels = {'shelter': 'Купить для приюта', 'phone': 'Телефон', 'address': 'Адрес доставки', 'payment_method': 'Способ оплаты'}
        help_texts = {'shelter': 'Выберите приют, если это подарок. Адрес подставим сами.'}

    def __init__(self, *args, online, points, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['address'].required = False
        self.fields['shelter'].queryset = Shelter.objects.order_by('name')
        if points > 0:
            self.fields['use_points'].help_text = f"{tr('У вас баллов:')} {points}. {tr('Ими можно оплатить до 30% заказа.')}"
        else:
            del self.fields['use_points']
        if not online:
            self.fields['payment_method'].choices = [(Order.PaymentMethod.CASH.value, tr(Order.PaymentMethod.CASH.label))]

    def clean(self):
        data = super().clean()
        if data.get('shelter'):
            data['address'] = f"{data['shelter'].name}, {data['shelter'].address}"
        elif not data.get('address'):
            self.add_error('address', tr('Укажите адрес или выберите приют.'))
        return data


class StatusForm(SiteForm):
    status = forms.ChoiceField(label='Статус', choices=Order.Status.choices)
    tracking_number = forms.CharField(label='Номер для отслеживания', max_length=60, required=False)
    comment = forms.CharField(label='Комментарий для покупателя', max_length=255, required=False)


class StockForm(SiteForm):
    change = forms.IntegerField(label='Изменение', min_value=-100000, max_value=100000,
                                help_text='Приход со знаком плюс, списание со знаком минус.')
    comment = forms.CharField(label='Причина', max_length=200, required=False)

    def clean_change(self):
        if not self.cleaned_data['change']:
            raise forms.ValidationError(tr('Укажите число больше или меньше нуля.'))
        return self.cleaned_data['change']


class PromoForm(SiteModelForm):
    class Meta:
        model = PromoCode
        fields = ('code', 'percent', 'min_total', 'starts_on', 'ends_on', 'max_uses', 'is_active')
        labels = {'code': 'Код', 'percent': 'Скидка, %', 'min_total': 'Заказ от, сомони', 'starts_on': 'Начало', 'ends_on': 'Конец',
                  'max_uses': 'Сколько раз можно применить', 'is_active': 'Действует'}

    def clean_code(self):
        code = self.cleaned_data['code'].strip().upper()
        if PromoCode.objects.filter(code__iexact=code).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError(tr('Такой промокод уже есть.'))
        return code


class GiftForm(SiteModelForm):
    class Meta:
        model = GiftCard
        fields = ('amount', 'message')
        labels = {'amount': 'Сумма, сомони', 'message': 'Пожелание'}


class RegularForm(SiteModelForm):
    class Meta:
        model = RegularDelivery
        fields = ('interval',)
        labels = {'interval': 'Как часто привозить'}
