from django.conf import settings
from django.contrib.auth import views as auth
from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path

from . import views
from .forms import LoginForm, NewPasswordForm, PasswordForm, ResetForm

urlpatterns = [
    path('register/', views.register, name='register'),
    path('login/', LoginView.as_view(template_name='accounts/login.html', authentication_form=LoginForm,
                                     redirect_authenticated_user=True), name='login'),
    path('logout/', LogoutView.as_view(), name='logout'),
    path('password/', auth.PasswordChangeView.as_view(template_name='form_page.html', form_class=PasswordForm, success_url='/profile/',
                                                       extra_context={'title': 'Сменить пароль', 'back': '/profile/'}), name='password-change'),
    path('password/reset/', auth.PasswordResetView.as_view(
        template_name='form_page.html', form_class=ResetForm, email_template_name='accounts/reset_email.txt',
        extra_email_context={'site_url': settings.SITE_URL.rstrip('/')}, subject_template_name='accounts/reset_subject.txt', success_url='/password/reset/sent/',
        extra_context={'title': 'Восстановить пароль', 'submit': 'Отправить письмо', 'back': '/login/'}), name='password_reset'),
    path('password/reset/sent/', views.reset_sent, name='password-reset-sent'),
    path('password/reset/<uidb64>/<token>/', auth.PasswordResetConfirmView.as_view(
        template_name='accounts/reset_confirm.html', form_class=NewPasswordForm, success_url='/login/'), name='password_reset_confirm'),
    path('profile/', views.profile, name='profile'),
    path('profile/edit/', views.edit_profile, name='profile-edit'),
    path('profile/photo/', views.profile_photo, name='profile-photo'),
]
