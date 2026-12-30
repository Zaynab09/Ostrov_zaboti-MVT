from django import forms
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm, PasswordResetForm, SetPasswordForm

from core.forms import SiteModelForm, StyledMixin, clean_photo
from core.i18n import tr
from .models import Profile, User


class LoginForm(StyledMixin, AuthenticationForm):
    pass


class PasswordForm(StyledMixin, PasswordChangeForm):
    pass


class ResetForm(StyledMixin, PasswordResetForm):
    pass


class NewPasswordForm(StyledMixin, SetPasswordForm):
    pass


class RegisterForm(SiteModelForm):
    password = forms.CharField(label='Пароль', min_length=6, widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}),
                               help_text='Не меньше 6 символов')

    class Meta:
        model = User
        fields = ('username', 'email')
        labels = {'username': 'Имя пользователя', 'email': 'Электронная почта'}
        help_texts = {'username': ''}

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data['password'])
        if commit:
            user.save()
        return user


class ProfileForm(SiteModelForm):
    email = forms.EmailField(label='Электронная почта')
    field_order = ('email', 'phone', 'country', 'address', 'age', 'bio', 'avatar')

    class Meta:
        model = Profile
        fields = ('phone', 'country', 'address', 'age', 'bio', 'avatar')
        labels = {'phone': 'Телефон', 'country': 'Страна', 'address': 'Адрес', 'age': 'Возраст', 'bio': 'О себе',
                  'avatar': 'Фотография'}
        widgets = {'avatar': forms.FileInput(attrs={'accept': 'image/*'}), 'address': forms.TextInput()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['email'].initial = self.instance.user.email

    def clean_email(self):
        email = self.cleaned_data['email']
        if User.objects.filter(email=email).exclude(pk=self.instance.user_id).exists():
            raise forms.ValidationError(tr('Этот адрес уже занят.'))
        return email

    def clean_age(self):
        age = self.cleaned_data['age']
        if age is not None and age < 5:
            raise forms.ValidationError(tr('Возраст должен быть не меньше 5 лет.'))
        return age

    def clean_avatar(self):
        return clean_photo(self.cleaned_data.get('avatar'))

    def clean(self):
        data = super().clean()
        if data.get('address') and not data.get('country'):
            self.add_error('country', tr('Укажите страну, если вы заполнили адрес.'))
        return data

    def save(self, commit=True):
        profile = super().save(commit)
        profile.user.email = self.cleaned_data['email']
        profile.user.save(update_fields=['email'])
        return profile
