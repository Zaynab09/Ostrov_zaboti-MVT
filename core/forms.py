import math
from io import BytesIO
from uuid import uuid4

from django import forms
from django.core.files.base import ContentFile
from PIL import Image, ImageOps

from .i18n import tr


class DateInput(forms.DateInput):
    input_type = 'date'

    def __init__(self, **kwargs):
        super().__init__(format='%Y-%m-%d', **kwargs)


class DateTimeInput(forms.DateTimeInput):
    input_type = 'datetime-local'

    def __init__(self, **kwargs):
        super().__init__(format='%Y-%m-%dT%H:%M', **kwargs)


class TimeInput(forms.TimeInput):
    input_type = 'time'

    def __init__(self, **kwargs):
        super().__init__(format='%H:%M', **kwargs)


class StyledMixin:
    """Подписи и варианты выбора на языке страницы, удобные поля для дат."""
    template_name = 'includes/form.html'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.label = tr(field.label) if field.label else field.label
            field.help_text = tr(field.help_text)
            if isinstance(field, forms.DateTimeField):
                field.widget = DateTimeInput(attrs=field.widget.attrs)
            elif isinstance(field, forms.DateField):
                field.widget = DateInput(attrs=field.widget.attrs)
            elif isinstance(field, forms.TimeField):
                field.widget = TimeInput(attrs=field.widget.attrs)
            elif isinstance(field.widget, forms.Textarea):
                field.widget.attrs['rows'] = field.widget.attrs.get('rows') if field.widget.attrs.get('rows') not in (None, '10') else 4
            elif isinstance(field, forms.ChoiceField) and not isinstance(field, forms.ModelChoiceField):
                field.choices = [(value, tr(label) if value != '' else '—') for value, label in field.choices]
            elif isinstance(field, forms.ModelChoiceField) and field.empty_label is not None:
                field.empty_label = '—'


class SiteForm(StyledMixin, forms.Form):
    pass


class SiteModelForm(StyledMixin, forms.ModelForm):
    pass


class FilterForm(forms.Form):
    """Поиск и фильтры над списком. Все поля необязательные."""
    template_name = 'includes/filter.html'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.required = False
            field.widget.attrs['aria-label'] = field.label
            if isinstance(field.widget, (forms.TextInput, forms.NumberInput)):
                field.widget.attrs['placeholder'] = field.label


def filter_choices(empty, choices):
    return [('', empty), *choices]


class CoordinatesMixin:
    """Широта и долгота указываются вместе."""

    def clean(self):
        data = super().clean()
        if 'latitude' in self.fields and 'latitude' in data and 'longitude' in data:
            lat, lng = data['latitude'], data['longitude']
            if (lat is None) != (lng is None):
                raise forms.ValidationError(tr('Укажите обе координаты.'))
            if any(value is not None and not math.isfinite(value) for value in (lat, lng)):
                raise forms.ValidationError(tr('Некорректные координаты.'))
        return data


def clean_photo(upload, limit_mb=10):
    """Убрать EXIF с координатами съёмки и исходное имя файла."""
    if not upload or not hasattr(upload, 'content_type'):
        return upload
    if upload.size > limit_mb * 1024 * 1024:
        raise forms.ValidationError(tr('Файл слишком большой.'))
    upload.seek(0)
    image = ImageOps.exif_transpose(Image.open(upload)).convert('RGB')
    image.thumbnail((1920, 1920))
    output = BytesIO()
    image.save(output, format='JPEG', quality=88)
    return ContentFile(output.getvalue(), name=f'{uuid4().hex}.jpg')


class PhotoMixin:
    def clean_photo(self):
        return clean_photo(self.cleaned_data.get('photo'))


DOCUMENTS = {'.pdf': b'%PDF', '.jpg': b'\xff\xd8\xff', '.jpeg': b'\xff\xd8\xff', '.png': b'\x89PNG'}


def clean_document(upload, limit_mb=5):
    """Принять только PDF, JPG или PNG. Проверяем не название, а начало самого файла."""
    if not upload or not hasattr(upload, 'content_type'):
        return upload
    if upload.size > limit_mb * 1024 * 1024:
        raise forms.ValidationError(tr('Файл должен быть не больше 5 МБ.'))
    ending = '.' + upload.name.rsplit('.', 1)[-1].lower()
    start = upload.read(8)
    upload.seek(0)
    if ending not in DOCUMENTS or not start.startswith(DOCUMENTS[ending]):
        raise forms.ValidationError(tr('Прикрепите PDF, JPG или PNG.'))
    return ContentFile(upload.read(), name=f'{uuid4().hex}{ending}')


class DocumentMixin:
    def clean_document(self):
        return clean_document(self.cleaned_data.get('document'))
