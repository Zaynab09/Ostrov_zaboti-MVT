from django import forms

from core.forms import FilterForm, PhotoMixin, SiteModelForm
from core.i18n import tr
from .models import Story, StoryComment


class StoryFilter(FilterForm):
    q = forms.CharField(label='Поиск по историям')


class StoryForm(PhotoMixin, SiteModelForm):
    class Meta:
        model = Story
        fields = ('title', 'content', 'animal', 'photo')
        labels = {'title': 'Заголовок', 'content': 'Ваша история', 'animal': 'Питомец', 'photo': 'Фотография'}
        widgets = {'photo': forms.FileInput(attrs={'accept': 'image/*'}), 'content': forms.Textarea(attrs={'rows': 10})}


class CommentForm(SiteModelForm):
    class Meta:
        model = StoryComment
        fields = ('text',)
        labels = {'text': 'Комментарий'}

    def clean_text(self):
        text = self.cleaned_data['text'].strip()
        if not text:
            raise forms.ValidationError(tr('Комментарий не может быть пустым.'))
        return text
