from django import forms

from core.forms import PhotoMixin, SiteForm, SiteModelForm
from .models import HelpRequest, PhotoReport


class ReportForm(PhotoMixin, SiteModelForm):
    class Meta:
        model = PhotoReport
        fields = ('text', 'photo')
        labels = {'text': 'Как дела у питомца', 'photo': 'Фотография'}
        widgets = {'photo': forms.FileInput(attrs={'accept': 'image/*'})}


class HelpForm(SiteModelForm):
    class Meta:
        model = HelpRequest
        fields = ('kind', 'text')
        labels = {'kind': 'Что случилось', 'text': 'Опишите подробнее'}


class AnswerForm(SiteForm):
    text = forms.CharField(label='Ответ', max_length=2000, widget=forms.Textarea)
