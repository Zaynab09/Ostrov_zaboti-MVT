from unittest.mock import patch

from django.core import mail
from django.test import override_settings

from accounts.models import Profile, User
from .base import SiteTest, image


class AccountTests(SiteTest):
    form = {'username': 'new', 'email': 'new@example.com', 'password': 'abcdef'}

    def test_register_creates_profile_and_sends_email(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.post('/register/', self.form)
        user = User.objects.get(username='new')
        self.assertEqual(user.role, 'user')
        self.assertTrue(Profile.objects.filter(user=user).exists())
        self.assertEqual(mail.outbox[0].to, ['new@example.com'])
        self.assertContains(self.client.get('/profile/'), 'new@example.com')

    def test_register_cannot_choose_role(self):
        self.post('/register/', {**self.form, 'role': 'admin', 'is_superuser': 'on'})
        user = User.objects.get(username='new')
        self.assertEqual((user.role, user.is_superuser), ('user', False))

    def test_register_rejects_used_email_and_short_password(self):
        response = self.post('/register/', {'username': 'x', 'email': 'anna@example.com', 'password': '123'}, status=200)
        self.assertEqual(set(response.context['form'].errors), {'email', 'password'})

    @override_settings(CELERY_BROKER_URL='redis://localhost:6379/0')
    def test_broken_queue_does_not_break_registration(self):
        with patch('accounts.tasks.send_welcome_email_task.apply_async', side_effect=RuntimeError), \
                self.assertLogs('core.utils', 'WARNING'), self.captureOnCommitCallbacks(execute=True):
            self.post('/register/', self.form)
        self.assertTrue(User.objects.filter(username='new').exists())

    def test_login_and_logout(self):
        self.post('/login/', {'username': 'anna', 'password': 'secret-pass'})
        self.assertEqual(self.client.get('/profile/').status_code, 200)
        self.post('/logout/')
        self.assertRedirects(self.client.get('/profile/'), '/login/?next=/profile/')

    def test_edit_profile_and_private_photo(self):
        self.post('/profile/edit/', {'email': 'a@example.com', 'country': 'Таджикистан', 'bio': 'Люблю кошек', 'avatar': image()}, self.user)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'a@example.com')
        self.assertEqual(self.client.get('/profile/photo/')['Content-Type'], 'image/jpeg')
        self.assertEqual(self.as_user(self.other).get('/profile/photo/').status_code, 404)

    def test_address_needs_country(self):
        response = self.post('/profile/edit/', {'email': 'a@example.com', 'address': 'Рудаки'}, self.user, status=200)
        self.assertIn('country', response.context['form'].errors)

    def test_language_switch(self):
        self.post('/language/', {'language': 'en', 'next': '/animals/'})
        self.assertContains(self.client.get('/animals/'), 'Animals')
        self.assertRedirects(self.client.post('/language/', {'language': 'tg', 'next': 'https://evil.example/'}), '/')
        self.assertContains(self.client.get('/'), 'lang="tg"')
