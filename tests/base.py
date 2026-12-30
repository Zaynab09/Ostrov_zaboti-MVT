import shutil
import tempfile
from datetime import datetime, time, timedelta
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image

from accounts.models import User
from animals.models import Animal, Shelter
from clinic.models import DoctorProfile, DoctorSchedule, Pet


def image(name='photo.png'):
    output = BytesIO()
    Image.new('RGB', (40, 40), 'orange').save(output, format='PNG')
    return SimpleUploadedFile(name, output.getvalue(), content_type='image/png')


@override_settings(CELERY_BROKER_URL='', PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SiteTest(TestCase):
    def setUp(self):
        # У каждого теста своя папка для файлов: тесты могут идти параллельно.
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        settings = override_settings(MEDIA_ROOT=folder)
        settings.enable()
        self.addCleanup(settings.disable)

    @classmethod
    def setUpTestData(cls):
        cls.user = cls.make('anna')
        cls.other = cls.make('boris')
        cls.admin = cls.make('chief', 'admin')
        cls.vet = cls.make('vet', 'doctor')
        cls.shelter = Shelter.objects.create(name='Приют', address='Душанбе', phone='1', latitude=38.57, longitude=68.78, district='Сино')
        cls.animal = Animal.objects.create(name='Бруно', added_by=cls.admin, shelter=cls.shelter, description='Рыжий пёс')
        cls.pet = Pet.objects.create(owner=cls.user, name='Мурка', species='cat')
        cls.doctor = DoctorProfile.objects.create(user=cls.vet, specialization='Терапевт', consultation_price=100)
        for day in range(7):
            DoctorSchedule.objects.create(doctor=cls.doctor, day_of_week=day, start_time=time(9), end_time=time(17))

    @staticmethod
    def make(name, role='user'):
        return User.objects.create_user(name, f'{name}@example.com', 'secret-pass', role=role)

    def tomorrow(self, hour=10, days=1):
        return timezone.make_aware(datetime.combine(timezone.localdate() + timedelta(days=days), time(hour)))

    def as_user(self, user):
        self.client.force_login(user)
        return self.client

    def post(self, url, data=None, user=None, status=302):
        """Отправить форму и убедиться, что действие удалось (или было отклонено с нужным кодом)."""
        if user:
            self.as_user(user)
        response = self.client.post(url, data or {})
        errors = response.context['form'].errors if status == 302 and response.status_code == 200 and response.context else ''
        self.assertEqual(response.status_code, status, errors)
        return response
