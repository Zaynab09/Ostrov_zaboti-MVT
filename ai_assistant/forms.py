from django import forms

from core.forms import SiteForm


class QuestionForm(SiteForm):
    message = forms.CharField(label='Ваш вопрос', max_length=2000, widget=forms.TextInput(attrs={'autocomplete': 'off', 'autofocus': True}))
