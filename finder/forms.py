from django import forms

from animals.models import Animal
from core.forms import SiteForm
from core.i18n import tr


class SearchForm(SiteForm):
    photo = forms.ImageField(label='Фотография питомца', help_text='Лучше, если питомец один и занимает большую часть кадра.',
                             widget=forms.FileInput(attrs={'accept': 'image/*'}))
    species = forms.ChoiceField(label='Вид', required=False, choices=[('', 'Все виды'), *Animal.Species.choices])

    def clean_photo(self):
        photo = self.cleaned_data['photo']
        if photo.size > 10 * 1024 * 1024:
            raise forms.ValidationError(tr('Файл слишком большой.'))
        return photo
