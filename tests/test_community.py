"""Кабинет приюта, уведомления, медкарта, сообщения, сопровождение и поиск по фото."""
from datetime import timedelta
from io import BytesIO
from unittest import skipUnless

from asgiref.sync import async_to_sync, sync_to_async
from channels.testing import WebsocketCommunicator
from django.conf import settings
from django.core import mail
from django.core.files import File
from django.test import Client, TransactionTestCase, override_settings
from django.utils import timezone
from PIL import Image, ImageOps

from accounts.models import User
from aftercare.models import FollowUp, Step
from animals.models import Animal, FosterApplication, LostFound, Shelter
from clinic.models import MedicalRecord, Vaccination
from crm.models import FinanceEntry, Supply
from finder import vision
from finder.models import Match
from messenger.models import Complaint, Conversation, Message
from messenger.service import open_conversation
from notifications.management.commands.telegram_bot import answer
from notifications.models import Notification
from notifications.service import notify_user, settings_for
from notifications.tasks import send_digests, send_reminders
from volunteers.models import ShelterStaff, VolunteerProfile
from .base import SiteTest, image


class ShelterTest(SiteTest):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.boss, cls.helper = cls.make('boss', 'shelter'), cls.make('helper', 'shelter')
        ShelterStaff.objects.create(shelter=cls.shelter, user=cls.boss)
        ShelterStaff.objects.create(shelter=cls.shelter, user=cls.helper, position='employee')
        cls.foreign = Shelter.objects.create(name='Чужой', address='x', phone='1')

    def setUp(self):
        super().setUp()
        self.base = f'/shelter-crm/{self.shelter.pk}/'


class CrmTests(ShelterTest):
    def test_only_own_shelter(self):
        for user, code in ((self.boss, 200), (self.helper, 200), (self.user, 403), (self.admin, 200)):
            self.assertEqual(self.as_user(user).get(self.base).status_code, code, user)
        self.as_user(self.boss)
        for page in ('', 'animals/', 'intakes/', 'applications/', 'supplies/', 'people/', 'finance/', 'card/'):
            self.assertEqual(self.client.get(self.base + page).status_code, 200, page)
            self.assertEqual(self.client.get(f'/shelter-crm/{self.foreign.pk}/{page}').status_code, 403, page)
        self.assertEqual(self.as_user(self.helper).get(self.base + 'finance/').status_code, 403)
        self.assertRedirects(self.client.get('/shelter-crm/'), self.base)

    def test_places_and_intake(self):
        self.post(self.base + 'card/', {'capacity': 3, 'phone': '1'}, self.boss)
        self.post(self.base + 'intakes/add/', {'name': 'Найда', 'species': 'dog', 'age_months': 10, 'description': 'Спокойная', 'source': 'street',
                                               'arrived_on': timezone.localdate(), 'condition': 'Хорошее'})
        self.shelter.refresh_from_db()
        self.assertEqual(self.shelter.free_places, 1)
        animal = Animal.objects.get(name='Найда')
        self.post(f'{self.base}animals/{animal.pk}/', {'kind': 'exam', 'title': 'Осмотр', 'day': timezone.localdate()})
        self.assertEqual(self.client.get(f'/shelter-crm/{self.foreign.pk}/animals/{animal.pk}/').status_code, 403)

    def test_supplies(self):
        self.post(self.base + 'supplies/add/', {'kind': 'food', 'name': 'Корм', 'unit': 'кг', 'quantity': 5, 'minimum': 3}, self.helper)
        supply = Supply.objects.get()
        url = f'{self.base}supplies/{supply.pk}/'
        self.post(url, {'change': -9}, status=200)
        self.post(url, {'change': '-2.5'})
        supply.refresh_from_db()
        self.assertEqual((float(supply.quantity), supply.is_low), (2.5, True))
        self.assertEqual(send_reminders(), [])
        self.assertTrue(self.boss.notifications.filter(title='Запасы заканчиваются').exists())

    def test_finance(self):
        entry = {'kind': 'expense', 'category': 'food', 'amount': 40, 'day': timezone.localdate(), 'comment': '=1+1'}
        self.post(self.base + 'finance/add/', entry, self.helper, status=403)
        self.post(self.base + 'finance/add/', entry, self.boss)
        self.assertContains(self.client.get(self.base + 'finance/'), '40')
        self.assertIn("'=1+1", self.client.get(self.base + 'finance/?export=csv').content.decode())
        self.post(f'{self.base}finance/{FinanceEntry.objects.get().pk}/delete/')

    def test_staff(self):
        self.post(self.base + 'people/', {'username': 'anna', 'position': 'employee'}, self.helper, status=403)
        self.post(self.base + 'people/', {'username': 'vet', 'position': 'employee'}, self.boss, status=200)
        self.post(self.base + 'people/', {'username': 'anna', 'position': 'employee'})
        self.user.refresh_from_db()
        self.assertEqual(self.user.role, 'shelter')
        self.post(f"{self.base}people/{ShelterStaff.objects.get(user=self.boss).pk}/remove/")
        self.assertTrue(ShelterStaff.objects.filter(user=self.boss).exists(), 'единственного менеджера убрать нельзя')
        self.post(f"{self.base}people/{ShelterStaff.objects.get(user=self.user).pk}/remove/")
        self.user.refresh_from_db()
        self.assertEqual(self.user.role, 'user')


class NotificationTests(SiteTest):
    def send(self, **changes):
        options = settings_for(self.user)
        for name, value in changes.items():
            setattr(options, name, value)
        options.save()
        self.user = User.objects.get(pk=self.user.pk)
        with self.captureOnCommitCallbacks(execute=True):
            notify_user(self.user, 'orders', 'Новости заказа', 'Едет', '/orders/', key='k')
            notify_user(self.user, 'orders', 'Новости заказа', 'Едет', '/orders/', key='k')

    def test_instant_and_open(self):
        self.send()
        self.assertEqual((len(mail.outbox), Notification.objects.count()), (1, 1))
        row = Notification.objects.get()
        self.post(f'/notifications/{row.pk}/', user=self.other, status=404)
        self.assertEqual(self.post(f'/notifications/{row.pk}/', user=self.user).url, '/orders/')

    def test_muted_and_without_email(self):
        self.send(muted=['orders'])
        self.assertFalse(Notification.objects.exists())
        self.send(muted=[], by_email=False)
        self.assertEqual((len(mail.outbox), Notification.objects.count()), (0, 1))

    def test_daily_digest(self):
        self.send(frequency='daily')
        self.assertEqual(len(mail.outbox), 0)
        send_digests()
        send_digests()
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('Едет', mail.outbox[0].body)

    def test_settings_page(self):
        self.post('/notifications/settings/', {'frequency': 'daily', 'topics': ['orders']}, self.user)
        options = settings_for(self.user)
        self.assertNotIn('orders', options.muted)
        self.assertIn('health', options.muted)

    @override_settings(TELEGRAM_BOT_TOKEN='token', TELEGRAM_BOT_NAME='island_bot')
    def test_telegram_link(self):
        url = self.post('/notifications/telegram/', user=self.user).url
        code = url.split('start=')[1]
        self.assertIn('устарела', answer('5', '/start wrong'))
        self.assertIn('Готово', answer('5', f'/start {code}'))
        self.assertIn('устарела', answer('6', f'/start {code}'))
        self.assertEqual(settings_for(self.user).telegram_chat, '5')

    def test_push_address_is_checked(self):
        body = {'endpoint': 'https://fcm.googleapis.com/x', 'keys': {'p256dh': 'a', 'auth': 'b'}}
        self.as_user(self.user)
        for endpoint, code in (('https://fcm.googleapis.com/x', 200), ('https://127.0.0.1/x', 400), ('https://evil.com/fcm.googleapis.com', 400),
                               ('http://fcm.googleapis.com/x', 400)):
            response = self.client.post('/notifications/push/', {**body, 'endpoint': endpoint}, content_type='application/json')
            self.assertEqual(response.status_code, code, endpoint)

    def test_reminders_once(self):
        today = timezone.localdate()
        Vaccination.objects.create(pet=self.pet, vaccine_name='Бешенство', date_given=today - timedelta(days=360), next_due_date=today + timedelta(days=5))
        MedicalRecord.objects.create(pet=self.pet, kind='note', title='Таблетка', remind_on=today)
        send_reminders()
        send_reminders()
        self.assertEqual(self.user.notifications.count(), 2)


class MedicalCardTests(SiteTest):
    def test_doctor_writes_only_with_permission(self):
        base, record = f'/clinic/pets/{self.pet.pk}/', {'kind': 'exam', 'title': 'Осмотр'}
        self.post(base + 'records/add/', record, self.vet, status=404)
        self.post(base + 'access/add/', {'username': 'vet', 'days': 7}, self.user)
        self.post(base + 'records/add/', record, self.vet, status=403)
        self.post(base + 'access/add/', {'username': 'vet', 'days': 7, 'can_write': 'on'}, self.user)
        self.post(base + 'records/add/', record, self.vet)
        self.post(base + 'weight/add/', {'weight_kg': 4.2, 'measured_on': timezone.localdate()})
        self.pet.refresh_from_db()
        self.assertEqual(float(self.pet.weight_kg), 4.2)
        row = MedicalRecord.objects.get()
        self.assertEqual(row.author, self.vet)
        self.assertTrue(self.user.notifications.filter(title='Врач дополнил медкарту').exists())
        self.assertEqual(self.as_user(self.user).get(f'{base}records/{row.pk}/').status_code, 404, 'заключение врача владелец не правит')
        self.assertTrue(b''.join(self.client.get(base + 'card.pdf').streaming_content).startswith(b'%PDF'))
        self.assertEqual(self.as_user(self.other).get(base + 'card.pdf').status_code, 404)


class MessengerTests(ShelterTest):
    def start(self, user, kind='shelter', pk=None):
        return self.post(f'/messages/start/{kind}/{pk or self.shelter.pk}/', user=user).url

    def test_conversation_is_private(self):
        url = self.start(self.user)
        self.assertEqual(self.start(self.user), url)
        self.post(url, {'text': 'Здравствуйте <b>'})
        self.assertEqual(self.as_user(self.other).get(url).status_code, 404)
        page = self.as_user(self.helper).get(url)
        self.assertContains(page, 'Здравствуйте &lt;b&gt;')
        self.assertNotContains(page, 'anna@example.com')
        self.assertEqual(self.boss.notifications.filter(category='messages').count(), 1)

    def test_antispam_and_block(self):
        url = self.start(self.user, 'doctor', self.doctor.pk)
        for number in range(12):
            self.post(url, {'text': f'Сообщение {number}'})
        self.assertEqual(Message.objects.count(), 10)
        Message.objects.all().delete()
        for _ in range(5):
            self.post(url, {'text': 'Купите'})
        self.assertEqual(Message.objects.count(), 3)
        Message.objects.all().delete()
        self.post(f'/messages/block/{self.user.pk}/', user=self.vet)
        self.post(url, {'text': 'Ответьте'}, self.user)
        self.assertFalse(Message.objects.exists())

    def test_complaint_and_ban(self):
        url = self.start(self.user, 'doctor', self.doctor.pk)
        self.post(url, {'text': 'Грубость'})
        message = Message.objects.get()
        self.post(f'/messages/complain/{message.pk}/', user=self.other, status=404)
        self.post(f'/messages/complain/{message.pk}/', user=self.vet)
        self.assertEqual(self.client.get('/messages/moderation/').status_code, 403)
        self.post(f'/messages/moderation/{Complaint.objects.get().pk}/', {'action': 'ban'}, self.admin)
        self.assertNotContains(self.as_user(self.vet).get(url), 'Грубость')
        self.post(url, {'text': 'Ещё'}, self.user)
        self.assertEqual(Message.objects.count(), 1)

    def test_volunteers_get_letters_only_from_staff(self):
        volunteer = self.make('vol', 'volunteer')
        profile = VolunteerProfile.objects.create(user=volunteer)
        self.post(f'/messages/start/volunteer/{profile.pk}/', user=self.user)
        self.assertFalse(Conversation.objects.exists())
        self.start(self.boss, 'volunteer', profile.pk)
        self.assertTrue(Conversation.objects.exists())


class SocketTests(TransactionTestCase):
    def test_live_chat(self):
        from server.asgi import application
        make = User.objects.create_user
        first, second, third = make('a', 'a@x.com', 'p'), make('b', 'b@x.com', 'p', role='admin'), make('c', 'c@x.com', 'p')
        chat = open_conversation('support', 0, first)

        def cookie(user):
            client = Client()
            client.force_login(user)
            return client.cookies[settings.SESSION_COOKIE_NAME].value

        def socket(user, origin=b'http://site.tj'):
            return WebsocketCommunicator(application, f'/ws/messages/{chat.pk}/', headers=[
                (b'host', b'site.tj'), (b'origin', origin), (b'cookie', f'{settings.SESSION_COOKIE_NAME}={cookies[user]}'.encode())])

        cookies = {user: cookie(user) for user in (first, second, third)}

        async def talk():
            for bad in (socket(third), socket(first, b'http://evil.com')):
                self.assertFalse((await bad.connect())[0])
            one, two = socket(first), socket(second)
            self.assertTrue((await one.connect())[0] and (await two.connect())[0])
            await one.send_json_to({'text': 'Привет'})
            self.assertEqual((await two.receive_json_from(5))['message']['text'], 'Привет')
            self.assertEqual((await one.receive_json_from(5))['message']['author'], 'a')
            await one.send_json_to({'text': ' '})
            self.assertIn('error', await one.receive_json_from(5))
            await one.disconnect()
            await two.disconnect()
            return await sync_to_async(Message.objects.count)()

        self.assertEqual(async_to_sync(talk)(), 1)


class AftercareTests(ShelterTest):
    def test_plan_report_and_help(self):
        row = FosterApplication.objects.create(user=self.user, animal=self.animal, phone='1', address='x')
        self.post(f'/applications/{row.pk}/review/', {'status': 'approved'}, self.helper)
        followup = FollowUp.objects.get()
        url = f'/aftercare/{followup.pk}/'
        self.assertEqual(followup.steps.count(), 11)
        self.assertEqual(self.as_user(self.other).get(url).status_code, 404)
        step = followup.steps.first()
        self.post(f'{url}steps/{step.pk}/', user=self.helper, status=404)
        self.post(f'{url}steps/{step.pk}/', user=self.user)
        self.assertEqual(followup.steps.exclude(done_at=None).count(), 1)
        self.post(url + 'report/', {'text': 'Спит на диване', 'photo': image()})
        self.post(url + 'help/', {'kind': 'advice', 'text': 'Не ест'})
        self.assertEqual(self.boss.notifications.filter(category='aftercare').count(), 2)
        self.post(f'{url}answer/help/{followup.help_requests.get().pk}/', {'text': 'x'}, status=403)
        self.post(f'{url}answer/help/{followup.help_requests.get().pk}/', {'text': 'Дайте время'}, self.helper)
        self.assertContains(self.as_user(self.user).get(url), 'Дайте время')
        self.assertEqual(self.client.get(f'{url}report/{followup.reports.get().pk}/photo/').status_code, 200)
        self.assertEqual(send_reminders(), [])
        self.assertTrue(self.user.notifications.filter(title='Напоминание о питомце').exists())

    def test_foster_plan_is_shorter(self):
        row = FosterApplication.objects.create(user=self.user, animal=self.animal, phone='1', address='x', application_type='foster', duration_days=5)
        self.post(f'/applications/{row.pk}/review/', {'status': 'approved'}, self.boss)
        self.assertEqual(Step.objects.count(), 5)


@skipUnless(vision.is_ready(), 'нужны библиотеки из requirements-ai.txt')
class FinderTests(SiteTest):
    def photo(self, name, changed=False):
        with Image.open(settings.BASE_DIR / 'static/island' / f'{name}.webp') as picture:
            picture = picture.convert('RGB')
            if changed:
                width, height = picture.size
                picture = ImageOps.mirror(picture.crop((width // 9, height // 12, width * 9 // 10, height * 19 // 20)))
            output = BytesIO()
            picture.save(output, format='JPEG')
        output.seek(0)
        return File(output, name=f'{name}.jpg')

    def notice(self, user, kind, photo, **data):
        with self.captureOnCommitCallbacks(execute=True):
            return LostFound.objects.create(author=user, post_type=kind, title='Пёс', species='dog', description='x', location='Сино', contact_phone='1',
                                            event_date=data.pop('day', timezone.localdate()), photo=photo, **data)

    def test_match_is_found_and_reviewed(self):
        lost = self.notice(self.user, 'lost', self.photo('bruno'))
        self.notice(self.other, 'found', self.photo('max'))
        self.assertFalse(Match.objects.filter(lost=lost).exists())
        found = self.notice(self.other, 'found', self.photo('bruno', True))
        match = Match.objects.get()
        self.assertEqual((match.lost, match.found), (lost, found))
        self.assertEqual(self.user.notifications.filter(category='matches').count(), 1)
        self.assertContains(self.as_user(self.user).get(f'/lost-found/{lost.pk}/'), 'Похожие объявления')
        self.assertNotContains(self.as_user(self.admin).get(f'/lost-found/{lost.pk}/'), 'Похожие объявления')
        self.post(f'/lost-found/matches/{match.pk}/', {'status': 'dismissed'}, self.admin, status=404)
        self.post(f'/lost-found/matches/{match.pk}/', {'status': 'dismissed'}, self.user)
        self.assertNotContains(self.client.get(f'/lost-found/{lost.pk}/'), 'Похожие объявления')

    def test_found_before_lost_is_not_a_match(self):
        self.notice(self.user, 'lost', self.photo('bruno'))
        self.notice(self.other, 'found', self.photo('bruno', True), day=timezone.localdate() - timedelta(days=9))
        self.assertFalse(Match.objects.exists())

    def test_search_page(self):
        notice = self.notice(self.other, 'found', self.photo('bruno'))
        self.as_user(self.user)
        response = self.client.post('/lost-found/photo-search/', {'photo': self.photo('bruno', True)})
        self.assertEqual(response.context['results'][0]['notice'], notice)
        self.assertEqual(self.client.post('/lost-found/photo-search/', {'photo': image('x.txt')}).status_code, 200)
