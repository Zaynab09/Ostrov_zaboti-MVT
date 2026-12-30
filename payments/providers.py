"""Платёжные системы.

У каждой системы четыре действия:
  start(payment)   вернуть адрес страницы оплаты;
  read(data)       проверить подпись ответа и вернуть Answer;
  check(payment)   самим спросить у системы, что с платежом;
  refund(payment)  попросить вернуть деньги.
"""
import hashlib
import hmac
from collections import namedtuple
from decimal import Decimal, InvalidOperation

import requests
from django.conf import settings
from django.urls import reverse

# status: paid, failed, refunded или waiting.
Answer = namedtuple('Answer', 'payment_id status amount reference key')


class ProviderError(Exception):
    pass


class BadSignature(ProviderError):
    pass


def sign(text, key):
    return hmac.new(key.encode(), text.encode(), hashlib.sha256).hexdigest()


def same(first, second):
    return hmac.compare_digest(str(first).encode(), str(second).encode())


def to_amount(value):
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


class Demo:
    """Учебная оплата: деньги не списываются, но путь тот же, с подписанным ответом."""
    name, title = 'demo', 'Учебная оплата'

    def start(self, payment, request):
        return reverse('payment-demo', args=[payment.pk])

    def make(self, payment, status):
        """Ответ, который прислала бы платёжная система."""
        data = {'payment': str(payment.pk), 'status': status, 'amount': f'{payment.amount:.2f}', 'reference': f'demo-{payment.pk.hex[:12]}'}
        data['signature'] = self.signature(data)
        return data

    def signature(self, data):
        text = '|'.join(str(data.get(name, '')) for name in ('payment', 'status', 'amount', 'reference'))
        return sign(text, 'demo-payments' + settings.SECRET_KEY)

    def read(self, data):
        if not same(self.signature(data), data.get('signature', '')):
            raise BadSignature
        if data['status'] not in ('paid', 'failed', 'refunded'):
            raise ProviderError('Неизвестный статус')
        return Answer(data['payment'], data['status'], to_amount(data['amount']), data['reference'],
                      f"demo:{data['reference']}:{data['status']}")

    def check(self, payment):
        return None  # У учебной системы нет своего сервера.

    def refund(self, payment):
        return self.read(self.make(payment, 'refunded'))


class Alif:
    """Alif Acquiring: https://docs.acquiring.alif.tj. Нужен договор и ключи терминала."""
    name, title = 'alif', 'Alif'
    STATUSES = {'ok': 'paid', 'failed': 'failed', 'canceled': 'refunded', 'pending': 'waiting'}

    def token(self, *parts):
        key = sign(settings.ALIF_PASSWORD, settings.ALIF_TERMINAL_ID)
        return sign(''.join(str(part) for part in parts), key)

    def call(self, path, body, **headers):
        try:
            response = requests.post(settings.ALIF_URL + path, json={'key': settings.ALIF_TERMINAL_ID, **body}, headers=headers, timeout=20)
            data = response.json()
        except (requests.RequestException, ValueError) as error:
            raise ProviderError(type(error).__name__) from error
        if response.status_code != 200 or not isinstance(data, dict) or data.get('code') not in (None, 200):
            raise ProviderError(f'Alif ответил с кодом {response.status_code}')
        return data

    def start(self, payment, request):
        callback = settings.SITE_URL.rstrip('/') + reverse('payment-webhook', args=['alif'])
        amount = f'{payment.amount:.2f}'
        data = self.call('/v2/', {
            'order_id': str(payment.pk), 'amount': amount, 'callback_url': callback, 'info': payment.title[:100], 'gate': 'korti_milli',
            'return_url': settings.SITE_URL.rstrip('/') + reverse('payment', args=[payment.pk]),
            'token': self.token(settings.ALIF_TERMINAL_ID, payment.pk, amount, callback)}, gate='korti_milli')
        if not str(data.get('url', '')).startswith('https://'):
            raise ProviderError('Alif не прислал адрес оплаты')
        return data['url']

    def answer(self, data):
        reference, status = str(data.get('transactionId') or ''), str(data.get('status') or '')
        if not same(self.token(data.get('orderId', ''), status, reference), data.get('token', '')):
            raise BadSignature
        return Answer(str(data['orderId']), self.STATUSES.get(status, 'waiting'), to_amount(data.get('amount')), reference,
                      f'alif:{reference}:{status}')

    def read(self, data):
        if data.get('event') not in ('cancel', 'confirm'):
            return self.answer(data)
        # Ответ об отмене подписан иначе и называет операцию, а не наш платёж.
        reference, status = str(data.get('transaction_id') or ''), str(data.get('status') or '')
        if not same(self.token(settings.ALIF_TERMINAL_ID, reference, status), data.get('token', '')):
            raise BadSignature
        from .models import Payment
        row = Payment.objects.filter(provider=self.name, reference=reference).exclude(reference='').first()
        if row is None:
            raise ProviderError('Операция не найдена')
        return Answer(str(row.pk), 'waiting', None, reference, f'alif:{reference}:cancel:{status}')

    def check(self, payment):
        return self.answer(self.call('/checktxn', {'orderId': str(payment.pk), 'token': self.token(settings.ALIF_TERMINAL_ID, payment.pk)}))

    def refund(self, payment):
        amount = f'{payment.amount:.2f}'
        self.call('/cancel/standard', {'transaction_id': payment.reference, 'amount': amount,
                                       'token': self.token(settings.ALIF_TERMINAL_ID, payment.reference, amount)})
        return None  # Результат придёт отдельным ответом.


PROVIDERS = {provider.name: provider for provider in (Demo(), Alif())}


def current():
    """Рабочая система, если есть ключи, иначе учебная. None: оплата на сайте выключена."""
    if settings.ALIF_TERMINAL_ID and settings.ALIF_PASSWORD:
        return PROVIDERS['alif']
    return PROVIDERS['demo'] if demo_allowed() else None


def demo_allowed():
    return settings.DEBUG or settings.MARKET_DEMO_PAYMENTS
