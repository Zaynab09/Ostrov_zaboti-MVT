from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from animals.models import Shelter
from core.demo import seed_sections
from volunteers.models import Event, ShelterStaff, Task, Team, VolunteerProfile

ACCOUNTS = (('demo_admin', 'admin'), ('demo_doctor', 'doctor'), ('demo_manager', 'shopmanager'),
            ('demo_volunteer', 'volunteer'), ('demo_shelter', 'shelter'), ('demo_user', 'user'))


class Command(BaseCommand):
    help = 'Создать учебные аккаунты для каждой роли и примеры заданий. Только для локального запуска.'

    def add_arguments(self, parser):
        parser.add_argument('--password', required=True, help='Пароль для всех учебных аккаунтов')

    @transaction.atomic
    def handle(self, *args, password, **options):
        if not settings.DEBUG:
            raise CommandError('Команда работает только при DEBUG=True.')
        shelter = Shelter.objects.order_by('pk').first()
        if not shelter:
            raise CommandError('Сначала выполните seed_demo.')
        users = {}
        for username, role in ACCOUNTS:
            user, created = get_user_model().objects.get_or_create(
                username=username, defaults={'email': f'{username}@example.invalid', 'role': role})
            if created:
                user.is_staff = user.is_superuser = role == 'admin'
                user.set_password(password)
                user.save()
            users[role] = user
            self.stdout.write(f'{username} · {user.get_role_display()} · {"создан" if created else "уже был"}')
        ShelterStaff.objects.get_or_create(shelter=shelter, user=users['shelter'])
        VolunteerProfile.objects.get_or_create(user=users['volunteer'], defaults={
            'bio': 'Помогаю по выходным.', 'skills': ['walking', 'transport'], 'districts': ['Сино'], 'has_car': True,
            'availability': [{'weekday': 5, 'start': '09:00', 'end': '13:00'}]})
        start = (timezone.localtime() + timedelta(days=2)).replace(hour=10, minute=0, second=0, microsecond=0)
        Task.objects.get_or_create(shelter=shelter, title='Выгулять собак утром', defaults={
            'kind': 'walking', 'description': 'Нужно погулять с двумя спокойными собаками около часа.',
            'district': 'Исмоили Сомони', 'starts_at': start, 'ends_at': start + timedelta(hours=2)})
        Task.objects.get_or_create(shelter=shelter, title='Отвезти кошку к врачу', defaults={
            'kind': 'transport', 'urgency': 'high', 'description': 'Плановый осмотр, дорога около 20 минут.',
            'district': 'Сино', 'starts_at': start + timedelta(days=1), 'pickup': 'Приют', 'dropoff': 'Ветклиника',
            'requires_car': True})
        Team.objects.get_or_create(shelter=shelter, name='Субботняя команда', district='Исмоили Сомони', defaults={
            'description': 'Встречаемся по субботам и помогаем приюту.'})
        Event.objects.get_or_create(shelter=shelter, title='День открытых дверей', defaults={
            'description': 'Знакомим гостей с питомцами приюта.', 'district': 'Исмоили Сомони', 'location': 'Двор приюта',
            'starts_at': start + timedelta(days=3), 'ends_at': start + timedelta(days=3, hours=4), 'capacity': 15})
        seed_sections(shelter, users)
        self.stdout.write(self.style.SUCCESS('Готово. Войдите с паролем, который вы указали.'))
