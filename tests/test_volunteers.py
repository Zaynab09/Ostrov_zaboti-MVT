from datetime import timedelta
from pathlib import Path
from unittest import skipUnless

from django.conf import settings
from django.utils import timezone

from animals.models import Shelter
from volunteers.models import Application, Certificate, Event, ShelterStaff, Task, Team, VolunteerProfile
from .base import SiteTest


class VolunteerTests(SiteTest):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.staff = cls.make('staff', 'shelter')
        ShelterStaff.objects.create(shelter=cls.shelter, user=cls.staff)
        cls.first, cls.second = cls.make('v1', 'volunteer'), cls.make('v2', 'volunteer')
        VolunteerProfile.objects.create(user=cls.first, has_car=True)
        VolunteerProfile.objects.create(user=cls.second)

    def task(self, **changes):
        start = self.tomorrow()
        return {'shelter': self.shelter.pk, 'title': 'Выгул', 'kind': 'walking', 'description': 'Погулять', 'urgency': 'normal',
                'district': 'Сино', 'starts_at': f'{start:%Y-%m-%dT%H:%M}', **changes}

    def create(self, **changes):
        self.post('/volunteers/tasks/add/', self.task(**changes), self.staff)
        return Task.objects.latest('pk')

    def test_access(self):
        self.assertContains(self.as_user(self.user).get('/volunteers/'), 'Создайте аккаунт')
        self.assertEqual(self.client.get('/volunteers/teams/').status_code, 403)
        self.post('/volunteers/tasks/add/', self.task(), self.first, status=403)
        foreign = Shelter.objects.create(name='Чужой', address='x', phone='1')
        self.post('/volunteers/tasks/add/', self.task(shelter=foreign.pk), self.staff, status=200)

    def test_task_from_response_to_certificate(self):
        task = self.create()
        url = f'/volunteers/tasks/{task.pk}/'
        for user in (self.first, self.second):
            self.post(url + 'apply/', {'message': 'Готов'}, user)
        chosen = Application.objects.get(volunteer__user=self.first)
        self.post(f'{url}assign/{chosen.pk}/', status=403)
        self.post(f'{url}assign/{chosen.pk}/', user=self.staff)
        self.assertEqual(Application.objects.get(volunteer__user=self.second).status, 'declined')
        self.post(url + 'complete/')
        self.post(url + 'complete/')
        self.assertEqual(Certificate.objects.count(), 1)
        self.assertContains(self.as_user(self.first).get('/volunteers/history/'), '+10')

    @skipUnless(Path(settings.VOLUNTEER_CERTIFICATE_FONT).exists(), 'нужен шрифт DejaVu Sans')
    def test_certificate_pdf_is_private(self):
        self.test_task_from_response_to_certificate()
        url = f'/volunteers/certificates/{Certificate.objects.get().number}.pdf'
        self.assertTrue(b''.join(self.client.get(url).streaming_content).startswith(b'%PDF'))
        self.assertEqual(self.as_user(self.second).get(url).status_code, 404)

    def test_route_and_equipment(self):
        self.post('/volunteers/tasks/add/', self.task(kind='transport'), self.staff, status=200)
        task = self.create(kind='transport', pickup='Айни 1', dropoff='Клиника', requires_car='on')
        url = f'/volunteers/tasks/{task.pk}/'
        self.post(url + 'apply/', user=self.second)
        self.assertFalse(task.applications.exists())
        self.post(url + 'apply/', user=self.first)
        self.assertNotContains(self.client.get(url), 'Айни 1')
        self.post(f'{url}assign/{task.applications.get().pk}/', user=self.staff)
        self.assertContains(self.as_user(self.first).get(url), 'Айни 1')

    def test_event_capacity_and_confirmation(self):
        start = self.tomorrow()
        self.post('/volunteers/events/add/', {'shelter': self.shelter.pk, 'title': 'Субботник', 'description': 'x', 'district': 'Сино',
                                              'location': 'Двор', 'starts_at': f'{start:%Y-%m-%dT%H:%M}',
                                              'ends_at': f'{start + timedelta(hours=2):%Y-%m-%dT%H:%M}', 'capacity': 1}, self.staff)
        event = Event.objects.get()
        url = f'/volunteers/events/{event.pk}/'
        self.post(url + 'join/', user=self.first)
        self.post(url + 'join/', user=self.second)
        person = event.participations.get()
        self.assertContains(self.client.get(f'/volunteers/events/?month={start:%Y-%m}'), 'Субботник')
        self.post(f'{url}confirm/{person.pk}/', user=self.staff)
        self.assertFalse(Certificate.objects.exists())
        Event.objects.update(starts_at=timezone.now() - timedelta(hours=3), ends_at=timezone.now() - timedelta(hours=1))
        self.post(f'{url}confirm/{person.pk}/')
        self.assertEqual(Certificate.objects.count(), 1)

    def test_profile_team_and_offer(self):
        fresh = self.make('v3', 'volunteer')
        task = self.create()
        self.as_user(fresh)
        self.assertRedirects(self.client.post(f'/volunteers/tasks/{task.pk}/apply/'), '/volunteers/profile/')
        self.post('/volunteers/profile/', {'day_0': '12:00-09:00'}, status=200)
        self.post('/volunteers/profile/', {'day_0': '09:00–11:00, 10:00–12:00'}, status=200)
        self.post('/volunteers/profile/', {'skills': ['photo'], 'districts': 'Сино, Сино', 'day_0': '15:00-18:00, 09:00–12:00'})
        row = fresh.volunteer_profile
        self.assertEqual((row.skills, row.districts, [s['start'] for s in row.availability]), (['photo'], ['Сино'], ['09:00', '15:00']))
        self.assertContains(self.client.get('/volunteers/profile/'), '09:00–12:00, 15:00–18:00')
        team = Team.objects.create(shelter=self.shelter, name='А', district='Сино')
        self.post(f'/volunteers/teams/{team.pk}/membership/')
        self.assertEqual(team.volunteers.count(), 1)
        self.post('/volunteers/offers/add/', {'district': 'Сино', 'conditions': 'Дом', 'starts_on': timezone.localdate(),
                                              'ends_on': timezone.localdate(), 'available_places': 1, 'active': 'on'})
        self.assertContains(self.as_user(self.staff).get('/volunteers/offers/'), 'Дом')
