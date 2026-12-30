from datetime import timedelta

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from clinic.models import Appointment, FoundReport, MedicalRecord, PetAccessGrant, PetPrivacySettings, Vaccination
from .base import SiteTest, image


class AppointmentTests(SiteTest):
    def book(self, moment, user=None, status=302, pet=None):
        return self.post(f'/clinic/doctors/{self.doctor.pk}/book/', {
            'pet': (pet or self.pet).pk, 'appointment_date': timezone.localtime(moment).strftime('%Y-%m-%dT%H:%M'), 'complaint': 'Кашель'},
            user or self.user, status)

    def test_booking_rules(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.book(self.tomorrow(10))
        self.assertEqual({m.to[0] for m in mail.outbox}, {'anna@example.com', 'vet@example.com'})
        self.book(self.tomorrow(10) + timedelta(minutes=20), status=200)
        self.book(self.tomorrow(20), status=200)
        self.book(self.tomorrow(10, days=-1), status=200)
        self.book(self.tomorrow(11))
        self.assertEqual(Appointment.objects.count(), 2)

    def test_cannot_book_someone_elses_pet(self):
        self.other.pets.create(name='Рекс')
        self.book(self.tomorrow(), self.other, status=200)

    def test_doctor_sees_medical_data_only_with_grant(self):
        self.book(self.tomorrow())
        row = Appointment.objects.get()
        self.assertNotContains(self.as_user(self.vet).get('/clinic/appointments/'), 'Кашель')
        self.post(f'/clinic/appointments/{row.pk}/update/', {'status': 'confirmed', 'doctor_notes': 'Тайно'})
        row.refresh_from_db()
        self.assertEqual((row.status, row.doctor_notes), ('confirmed', None))
        self.post(f'/clinic/pets/{self.pet.pk}/access/add/', {'username': 'vet', 'days': 3}, self.user)
        self.assertContains(self.as_user(self.vet).get('/clinic/appointments/'), 'Кашель')
        self.post(f'/clinic/appointments/{row.pk}/update/', {'status': 'completed', 'doctor_notes': 'Здоров'})
        self.assertContains(self.as_user(self.user).get(f'/clinic/pets/{self.pet.pk}/'), 'Здоров')

    def test_review_after_completed_visit_once(self):
        url, data = f'/clinic/doctors/{self.doctor.pk}/', {'rating': 5, 'comment': 'Спасибо'}
        self.post(url, data, self.user, status=403)
        Appointment.objects.create(patient=self.user, pet=self.pet, doctor=self.doctor, appointment_date=timezone.now(), complaint='x', status='completed')
        self.post(url, data)
        self.post(url, data, status=403)

    def test_cancel(self):
        self.book(self.tomorrow())
        row = Appointment.objects.get()
        self.post(f'/clinic/appointments/{row.pk}/cancel/', user=self.other, status=404)
        self.post(f'/clinic/appointments/{row.pk}/cancel/', user=self.user)
        self.post(f'/clinic/appointments/{row.pk}/update/', {'status': 'completed'}, status=404)

    def test_schedule_belongs_to_doctor(self):
        url, data = f'/clinic/doctors/{self.doctor.pk}/schedule/', {'day_of_week': 0, 'start_time': '10:00', 'end_time': '12:00'}
        self.post(url, data, self.user, status=403)
        self.post(url, data, self.vet)
        self.assertEqual(self.doctor.schedules.get(day_of_week=0).start_time.hour, 10)


class PassportTests(SiteTest):
    def setUp(self):
        self.base = f'/clinic/pets/{self.pet.pk}/'
        self.public = f'/p/{self.pet.public_slug}'

    def publish(self, **changes):
        self.post(self.base + 'passport/', {'published': 'on', 'accept_reports': 'on', **changes}, self.user)

    def test_medical_card_is_private(self):
        self.post(self.base + 'records/add/', {'kind': 'note', 'title': 'Анализ', 'document': SimpleUploadedFile('a.pdf', b'%PDF secret')}, self.user)
        document = f'{self.base}records/{MedicalRecord.objects.get().pk}/document/'
        self.assertEqual(b''.join(self.client.get(document).streaming_content), b'%PDF secret')
        self.as_user(self.other)
        for url in (self.base, document, self.base + 'passport/', self.base + 'qr.png', self.base + 'edit/'):
            self.assertEqual(self.client.get(url).status_code, 404, url)
        grant = PetAccessGrant.objects.create(pet=self.pet, user=self.other, expires_at=timezone.now() + timedelta(days=1))
        self.assertContains(self.client.get(self.base), 'Анализ')
        self.assertEqual(self.client.get(self.base + 'edit/').status_code, 404)
        self.post(self.base + 'delete/', status=404)
        grant.expires_at = timezone.now()
        grant.save()
        self.assertEqual(self.client.get(self.base).status_code, 404)

    def test_public_card_shows_only_chosen_fields(self):
        self.assertEqual(self.client.get(self.public).status_code, 404)
        self.publish(phone='900-111', microchip='CHIP-1')
        self.client.logout()
        page = self.client.get(self.public)
        self.assertContains(page, 'Мурка')
        self.assertNotContains(page, '900-111')
        self.assertNotContains(page, 'CHIP-1')
        self.publish(phone='900-111', show_phone='on', missing='on', missing_since=timezone.localdate(), missing_area='Сино')
        self.assertContains(self.client.get(self.public), '900-111')

    def test_missing_needs_date_and_area(self):
        self.post(self.base + 'passport/', {'missing': 'on'}, self.user, status=200)

    def test_found_reports(self):
        self.publish()
        self.client.logout()
        with self.captureOnCommitCallbacks(execute=True):
            self.post(self.public, {'message': 'Видел у рынка', 'latitude': '38.5', 'longitude': '68.7'})
        row = FoundReport.objects.get()
        self.assertIsNone(row.latitude, 'без согласия координаты не сохраняются')
        self.assertIsNotNone(row.notified_at)
        self.assertIn('Видел у рынка', mail.outbox[0].body)
        self.post(self.public, {}, status=200)
        for _ in range(7):
            self.post(self.public, {'message': 'x'})
        self.post(self.public, {'message': 'x'}, status=429)
        self.publish(accept_reports='')
        PetPrivacySettings.objects.update(accept_reports=False)
        self.post(self.public, {'message': 'x'}, status=404)

    def test_qr_files(self):
        self.as_user(self.user)
        for kind in ('png', 'svg'):
            self.assertEqual(self.client.get(f'{self.base}qr.{kind}').status_code, 200)
        self.assertEqual(self.client.get(self.base + 'qr.exe').status_code, 404)

    def test_pet_photo_and_vaccination(self):
        self.post(self.base + 'edit/', {'name': 'Мурка', 'species': 'cat', 'age_months': 5, 'photo': image()}, self.user)
        self.assertEqual(self.client.get(self.base + 'photo/')['Content-Type'], 'image/jpeg')
        data = {'vaccine_name': 'Рабизин', 'date_given': '2025-01-01', 'next_due_date': '2024-01-01'}
        self.post(self.base + 'vaccinations/add/', data, status=200)
        self.post(self.base + 'vaccinations/add/', {**data, 'next_due_date': '2026-01-01'})
        self.assertContains(self.client.get('/clinic/pets/'), 'Пора сделать прививку')
        self.assertEqual(self.as_user(self.other).get(self.base + 'photo/').status_code, 404)
        self.post(f'{self.base}vaccinations/{Vaccination.objects.get().pk}/delete/', status=404)
