from django import forms

from core.forms import SiteModelForm
from .models import Category, NotificationSettings


class SettingsForm(SiteModelForm):
    topics = forms.MultipleChoiceField(label='О чём сообщать', choices=Category.choices, required=False,
                                       widget=forms.CheckboxSelectMultiple)

    class Meta:
        model = NotificationSettings
        fields = ('frequency', 'by_email', 'by_telegram', 'by_push')
        labels = {'frequency': 'Как часто', 'by_email': 'Письма на почту', 'by_telegram': 'Telegram',
                  'by_push': 'Уведомления в браузере'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial['topics'] = [value for value in Category.values if value not in self.instance.muted]

    def save(self, commit=True):
        self.instance.muted = [value for value in Category.values if value not in self.cleaned_data['topics']]
        return super().save(commit)
