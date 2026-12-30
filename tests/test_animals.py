from django.core import mail
from django.utils import timezone

from animals.models import Animal, FosterApplication, LostFound, MapSubscription, Shelter, Sighting
from volunteers.models import ShelterStaff
from .base import SiteTest, image


class AnimalTests(SiteTest):
    application = {'application_type': 'adoption', 'phone': '900', 'address': 'Душанбе'}

    def animal_form(self, **changes):
        return {'name': 'Рекс', 'species': 'dog', 'age_months': 5, 'description': 'Добрый', 'status': 'looking_for_home', **changes}

    def test_owner_can_edit_and_stranger_cannot(self):
        self.post('/animals/add/', self.animal_form(photo=image(), is_popular='on'), self.user)
        animal = Animal.objects.get(name='Рекс')
        self.assertEqual((animal.added_by, animal.is_popular), (self.user, False))
        self.post(f'/animals/{animal.pk}/edit/', self.animal_form(name='Рекс 2'))
        self.assertEqual(self.as_user(self.other).get(f'/animals/{animal.pk}/edit/').status_code, 404)
        self.post(f'/animals/{animal.pk}/delete/', status=404)
        self.post(f'/animals/{animal.pk}/delete/', user=self.user)
        self.assertFalse(Animal.objects.filter(pk=animal.pk).exists())

    def test_search_ignores_cyrillic_case_and_filters_work(self):
        self.assertContains(self.client.get('/animals/?q=бРУНО'), 'Бруно')
        self.assertNotContains(self.client.get('/animals/?species=cat'), 'Бруно')
        self.assertContains(self.client.get(f'/animals/?shelter={self.shelter.pk}&order=young'), 'Бруно')

    def test_bookmark_toggles(self):
        url = f'/animals/{self.animal.pk}/save/'
        self.post(url, user=self.user)
        self.assertContains(self.client.get('/profile/'), 'Бруно')
        self.post(url)
        self.assertFalse(self.user.saved_animals.exists())

    def test_admin_approves_application(self):
        """В исходном проекте это действие заканчивалось ошибкой 500."""
        self.post(f'/animals/{self.animal.pk}/apply/', self.application, self.user)
        row = FosterApplication.objects.get()
        self.post(f'/applications/{row.pk}/review/', {'status': 'approved'}, self.other, status=403)
        with self.captureOnCommitCallbacks(execute=True):
            self.post(f'/applications/{row.pk}/review/', {'status': 'approved', 'admin_comment': 'Ждём'}, self.admin)
        row.refresh_from_db()
        self.animal.refresh_from_db()
        self.assertEqual((row.status, self.animal.status), ('approved', 'adopted'))
        self.assertIn('Ждём', mail.outbox[0].body)
        self.assertEqual(self.as_user(self.user).get(f'/applications/{row.pk}/edit/').status_code, 404)

    def test_foster_changes_status_and_needs_duration(self):
        url, data = f'/animals/{self.animal.pk}/apply/', {**self.application, 'application_type': 'foster'}
        response = self.post(url, data, self.user, status=200)
        self.assertIn('duration_days', response.context['form'].errors)
        self.post(url, {**data, 'duration_days': 7})
        self.post(f'/applications/{FosterApplication.objects.get().pk}/review/', {'status': 'approved'}, self.admin)
        self.animal.refresh_from_db()
        self.assertEqual(self.animal.status, 'on_foster')

    def test_shelter_staff_review_only_their_own(self):
        staff, stranger = self.make('staff', 'shelter'), self.make('stranger', 'shelter')
        ShelterStaff.objects.create(shelter=self.shelter, user=staff)
        ShelterStaff.objects.create(shelter=Shelter.objects.create(name='Чужой', address='x', phone='1'), user=stranger)
        self.post(f'/animals/{self.animal.pk}/apply/', self.application, self.user)
        self.assertEqual(staff.notifications.get().category, 'applications')
        url = f'/applications/{FosterApplication.objects.get().pk}/review/'
        self.post(url, {'status': 'approved'}, stranger, status=403)
        self.assertEqual(self.client.get(f'/animals/{self.animal.pk}/edit/').status_code, 404)
        self.post(url, {'status': 'approved'}, staff)
        self.assertEqual(FosterApplication.objects.get().status, 'approved')
        self.assertEqual(self.client.get(f'/animals/{self.animal.pk}/edit/').status_code, 200)

    def test_user_cannot_add_animal_to_foreign_shelter(self):
        self.post('/animals/add/', self.animal_form(shelter=self.shelter.pk), self.user)
        self.assertIsNone(Animal.objects.get(name='Рекс').shelter)

    def test_duplicate_application_is_rejected(self):
        url = f'/animals/{self.animal.pk}/apply/'
        self.post(url, self.application, self.user)
        self.post(url, self.application, status=200)
        self.assertEqual(FosterApplication.objects.count(), 1)

    def test_applications_are_private(self):
        self.post(f'/animals/{self.animal.pk}/apply/', {**self.application, 'phone': '555-777'}, self.user)
        self.assertNotContains(self.as_user(self.other).get('/applications/'), '555-777')
        self.assertContains(self.as_user(self.admin).get('/applications/'), '555-777')
        row = FosterApplication.objects.get()
        self.post(f'/applications/{row.pk}/withdraw/', user=self.other, status=404)
        self.post(f'/applications/{row.pk}/withdraw/', user=self.user)
        self.assertFalse(FosterApplication.objects.exists())

    def test_only_admin_manages_shelters(self):
        data = {'name': 'Новый', 'address': 'Сино', 'phone': '1'}
        self.post('/shelters/add/', data, self.user, status=403)
        self.post('/shelters/add/', data, self.admin)
        self.assertTrue(Shelter.objects.filter(name='Новый').exists())


class LostFoundTests(SiteTest):
    def notice(self, **changes):
        return {'post_type': 'lost', 'title': 'Кот пропал', 'species': 'cat', 'description': 'Дом 15, кв. 4', 'location': 'Айни 15',
                'event_date': timezone.localdate(), 'contact_phone': '900', 'approx_radius_m': 350, 'district': 'Сино',
                'latitude': 38.57, 'longitude': 68.78, **changes}

    def test_public_notice_hides_exact_place(self):
        self.post('/lost-found/add/', self.notice(), self.user)
        row = LostFound.objects.get()
        self.assertNotEqual((row.latitude, row.longitude), (row.public_latitude, row.public_longitude))
        page = self.as_user(self.other).get(f'/lost-found/{row.pk}/')
        self.assertNotContains(page, 'Айни 15')
        self.assertNotContains(page, 'кв. 4')
        marker = next(m for m in self.client.get('/map/').context['markers'] if m['kind'] == 'lost')
        self.assertEqual(marker['lat'], row.public_latitude)

    def test_sighting_email_and_resolve(self):
        self.post('/lost-found/add/', self.notice(), self.user)
        row = LostFound.objects.get()
        with self.captureOnCommitCallbacks(execute=True):
            self.post(f'/lost-found/{row.pk}/sighting/', {'seen_at': '2026-01-05T10:00', 'latitude': 38.5, 'longitude': 68.7,
                                                         'photo': image()}, self.other)
        self.assertEqual(mail.outbox[-1].to, ['anna@example.com'])
        photo = f'/sightings/{Sighting.objects.get().pk}/photo/'
        self.assertEqual(self.client.get(photo).status_code, 404)
        self.assertEqual(self.as_user(self.user).get(photo).status_code, 200)
        self.post(f'/lost-found/{row.pk}/resolve/', user=self.other, status=404)
        self.post(f'/lost-found/{row.pk}/resolve/', user=self.user)
        self.assertEqual(self.client.get(f'/lost-found/{row.pk}/sighting/').status_code, 404)

    def test_phone_is_shown_only_with_permission(self):
        self.post('/lost-found/add/', self.notice(contact_phone='900-111'), self.user)
        url = f'/lost-found/{LostFound.objects.get().pk}/'
        self.assertContains(self.client.get(url), '900-111')
        self.assertNotContains(self.as_user(self.other).get(url), '900-111')
        self.assertNotContains(self.client.get('/map/'), '900-111')
        LostFound.objects.update(show_phone=True)
        self.assertContains(self.client.get(url), '900-111')

    def test_future_date_and_single_coordinate_are_rejected(self):
        self.post('/lost-found/add/', self.notice(event_date='2999-01-01'), self.user, status=200)
        self.post('/lost-found/add/', self.notice(longitude=''), status=200)

    def test_map_radius_and_subscription(self):
        near, far = '/map/?radius_km=1&latitude=38.57&longitude=68.78', '/map/?radius_km=1&latitude=39&longitude=68'
        self.assertEqual(len(self.client.get(near + '&kind=shelter').context['markers']), 1)
        self.assertEqual(self.client.get(far).context['markers'], [])
        self.assertEqual(self.client.get('/map/?radius_km=nan&latitude=x&district=y&kind=z').status_code, 200)
        self.post('/map/subscribe/', {'radius_km': 3, 'latitude': 38.57, 'longitude': 68.78}, self.other)
        with self.captureOnCommitCallbacks(execute=True):
            self.post('/lost-found/add/', self.notice(), self.user)
        self.assertEqual(mail.outbox[-1].to, ['boris@example.com'])
        self.post(f'/map/subscriptions/{MapSubscription.objects.get().pk}/delete/', user=self.other)
