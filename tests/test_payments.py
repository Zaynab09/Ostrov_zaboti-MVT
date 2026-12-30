import json
from unittest.mock import patch

from django.test import override_settings
from django.utils import timezone

from crm.models import FinanceEntry
from payments.models import Fund, Payment, PaymentEvent, RecurringDonation
from payments.providers import PROVIDERS, sign
from payments.service import next_date
from .base import SiteTest, image


@override_settings(MARKET_DEMO_PAYMENTS=True)
class FundTests(SiteTest):
    def setUp(self):
        super().setUp()
        self.fund = Fund.objects.create(title='Операция Бруно', description='Лечение', animal=self.animal, author=self.admin, goal=5000, status='active')

    def give(self, amount, user=None, result='paid', **data):
        if user:
            self.as_user(user)
        else:
            self.client.logout()
        page = self.post(f'/funds/{self.fund.pk}/donate/', {'amount': amount, **data}).url
        self.post(page, {'result': result})
        return Payment.objects.order_by('-created_at').first()

    def webhook(self, data, provider='demo'):
        return self.client.post(f'/payments/webhook/{provider}/', json.dumps(data), content_type='application/json').status_code

    def test_progress_like_in_the_example(self):
        """Пример: цель 5000, собрано 3750 (75%), осталось 1250."""
        self.give(3000, self.user)
        self.give(500, self.user)
        self.give(250)
        self.give(999, self.other, 'failed')
        self.assertEqual((self.fund.collected, self.fund.percent, self.fund.left, self.fund.people), (3750, 75, 1250, 2))
        self.assertContains(self.client.get(f'/funds/{self.fund.pk}/'), '75%')
        self.assertEqual(FinanceEntry.objects.filter(shelter=self.shelter, kind='income').count(), 3)

    def test_new_fund_needs_review(self):
        self.animal.added_by = self.user
        self.animal.save()
        data = {'title': 'Мой сбор', 'kind': 'treatment', 'description': 'Нужно', 'animal': self.animal.pk, 'goal': 100}
        self.post('/funds/add/', data, self.other, status=200)
        self.post('/funds/add/', data, self.user)
        fund = Fund.objects.get(title='Мой сбор')
        self.assertEqual(self.as_user(self.other).get(f'/funds/{fund.pk}/').status_code, 404)
        self.post(f'/funds/{fund.pk}/donate/', {'amount': 10}, status=404)
        self.post(f'/funds/{fund.pk}/review/', {'decision': 'active'}, self.user, status=403)
        self.post(f'/funds/{fund.pk}/review/', {'decision': 'active'}, self.admin)
        self.assertEqual(self.as_user(self.other).get(f'/funds/{fund.pk}/').status_code, 200)

    def test_webhook_signature_amount_and_repeat(self):
        self.as_user(self.user)
        self.post(f'/funds/{self.fund.pk}/donate/', {'amount': 100})
        payment = Payment.objects.get()
        good = PROVIDERS['demo'].make(payment, 'paid')
        self.assertEqual(self.webhook({**good, 'signature': 'x'}), 400)
        self.assertEqual(self.webhook({**good, 'amount': '1.00'}), 400)
        self.assertEqual(self.webhook([]), 400)
        self.assertEqual(self.fund.collected, 0)
        for _ in range(3):
            self.assertEqual(self.webhook(good), 200)
        self.assertEqual((self.fund.collected, PaymentEvent.objects.count(), FinanceEntry.objects.count()), (100, 1, 1))
        wrong = {**good, 'amount': '1.00', 'reference': 'other'}
        wrong['signature'] = PROVIDERS['demo'].signature(wrong)
        Payment.objects.update(status='new')
        self.webhook(wrong)
        self.assertEqual(Payment.objects.get().status, 'new', 'подпись верна, но сумма другая')

    def test_refund(self):
        payment = self.give(100, self.user)
        url = f'/payments/{payment.pk}/'
        self.post(url + 'refund/', {'reason': 'Ошибся'}, self.other, status=404)
        self.post(url + 'refund/', {'reason': 'Ошибся'}, self.user)
        refund = f'/payments/refunds/{payment.refund.pk}/'
        self.post(refund, {'decision': 'approve'}, status=403)
        for _ in range(2):
            self.post(refund, {'decision': 'approve'}, self.admin)
        payment.refresh_from_db()
        self.assertEqual((payment.status, self.fund.collected, PaymentEvent.objects.count()), ('refunded', 0, 2))
        self.assertEqual(self.as_user(self.other).get(url).status_code, 404)

    def test_guest_sees_only_own_payment(self):
        payment = self.give(20)
        url = f'/payments/{payment.pk}/'
        self.assertContains(self.client.get(url), 'Операция Бруно')
        self.client.logout()
        self.assertEqual(self.as_user(self.other).get(url).status_code, 404)

    def test_recurring(self):
        self.give(30, self.user, repeat='month')
        plan = RecurringDonation.objects.get()
        self.assertGreater(plan.next_on, timezone.localdate())
        RecurringDonation.objects.update(next_on=timezone.localdate())
        from notifications.tasks import send_reminders
        self.assertEqual(send_reminders(), [])
        send_reminders()
        self.assertEqual(self.user.notifications.filter(title='Время регулярного пожертвования').count(), 1)
        self.post(self.post(f'/payments/recurring/{plan.pk}/', user=self.user).url, {'result': 'paid'})
        self.assertEqual(self.fund.collected, 60)
        self.assertEqual(next_date(timezone.datetime(2026, 1, 31).date(), 'month', timezone.datetime(2026, 2, 1).date()).isoformat(), '2026-02-28')

    def test_reports_and_check_page(self):
        self.give(100, self.user)
        report = {'title': 'Чек', 'amount': 80}
        self.post(f'/funds/{self.fund.pk}/reports/add/', report, self.other, status=403)
        self.post(f'/funds/{self.fund.pk}/reports/add/', {**report, 'photo': image()}, self.admin)
        self.assertEqual(self.fund.spent, 80)
        self.assertEqual(self.user.notifications.filter(title='Новый отчёт по сбору').count(), 1)
        self.assertEqual(self.client.get('/payments/check/').status_code, 200)
        self.assertIn('Операция Бруно', self.client.get('/payments/check/export.csv').content.decode())
        self.assertEqual(self.as_user(self.user).get('/payments/check/').status_code, 403)

    @override_settings(ALIF_TERMINAL_ID='101', ALIF_PASSWORD='pass')
    def test_alif_protocol(self):
        alif, calls = PROVIDERS['alif'], []

        def answer(path, body, **headers):
            calls.append((path, body))
            if path == '/v2/':
                return {'url': 'https://test-web.alif.tj/pay'}
            if path == '/cancel/standard':
                return {}
            status = 'canceled' if any(name == '/cancel/standard' for name, _ in calls) else 'ok'
            return {'orderId': body['orderId'], 'transactionId': '77', 'status': status, 'amount': 50,
                    'token': alif.token(body['orderId'], status, '77')}

        with patch.object(alif, 'call', side_effect=answer):
            response = self.post(f'/funds/{self.fund.pk}/donate/', {'amount': 50}, self.user)
            self.assertEqual(response.url, 'https://test-web.alif.tj/pay')
            payment, body = Payment.objects.get(), calls[0][1]
            self.assertEqual(body['token'], sign(f"101{payment.pk}50.00{body['callback_url']}", sign('pass', '101')))
            data = {'orderId': str(payment.pk), 'transactionId': '77', 'status': 'ok', 'amount': 50, 'event': 'payment'}
            self.assertEqual(self.webhook({**data, 'token': 'x'}, 'alif'), 400)
            self.assertEqual(self.webhook({**data, 'token': alif.token(payment.pk, 'ok', '77')}, 'alif'), 200)
            self.assertEqual(self.fund.collected, 50)
            self.post(f'/payments/{payment.pk}/refund/', {'reason': 'Ошибся'})
            self.post(f'/payments/refunds/{payment.refund.pk}/', {'decision': 'approve'}, self.admin)
            self.assertEqual(self.fund.collected, 50, 'ждём ответ об отмене')
            self.assertEqual(self.webhook({'event': 'cancel', 'terminal_id': '101', 'transaction_id': '77', 'status': 'ok',
                                           'token': alif.token('101', '77', 'ok')}, 'alif'), 200)
        self.assertEqual(self.fund.collected, 0)

    @override_settings(MARKET_DEMO_PAYMENTS=False)
    def test_without_provider_nothing_is_paid(self):
        self.post(f'/funds/{self.fund.pk}/donate/', {'amount': 50}, self.user)
        self.assertFalse(Payment.objects.exists())
        self.assertEqual(self.webhook({}), 404)
