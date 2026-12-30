"""Правила платежей: создание, подтверждение, возврат и сверка."""
import calendar
from datetime import timedelta
from uuid import UUID

from django.db import transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from notifications.models import Category
from notifications.service import notify_many, notify_user, site_admins
from .models import Payment, PaymentEvent, Refund
from .providers import PROVIDERS, ProviderError, current


def next_date(day, interval, today):
    """Следующая дата регулярного платежа, обязательно в будущем."""
    first = day.day
    while day <= today:
        if interval == 'week':
            day += timedelta(days=7)
        else:
            year, month = (day.year + 1, 1) if day.month == 12 else (day.year, day.month + 1)
            day = day.replace(year=year, month=month, day=min(first, calendar.monthrange(year, month)[1]))
    return day


def create_payment(user, amount, title, **purpose):
    provider = current()
    if provider is None:
        raise ProviderError('Оплата выключена')
    return Payment.objects.create(user=user if user.is_authenticated else None, amount=amount, title=title[:200], provider=provider.name, **purpose)


def receive(provider_name, data):
    """Ответ от платёжной системы. Подпись проверяет сама система, а мы ещё раз спрашиваем её о платеже."""
    provider = PROVIDERS[provider_name]
    answer = provider.read(data)
    payment = find(answer.payment_id, provider_name)
    checked = provider.check(payment)
    return apply_answer(payment.pk, checked or answer)


def find(payment_id, provider_name):
    try:
        return Payment.objects.get(pk=UUID(str(payment_id)), provider=provider_name)
    except (ValueError, Payment.DoesNotExist) as error:
        raise ProviderError('Платёж не найден') from error


@transaction.atomic
def apply_answer(payment_id, answer):
    """Учесть ответ один раз. Повторный ответ с тем же ключом ничего не меняет."""
    payment = Payment.objects.select_for_update().get(pk=payment_id)
    if answer.status == 'waiting' or str(payment.pk) != str(answer.payment_id):
        return payment
    wrong_amount = answer.amount is None or answer.amount != payment.amount
    event, created = PaymentEvent.objects.get_or_create(key=answer.key, defaults={
        'payment': payment, 'status': answer.status, 'amount': answer.amount, 'note': 'Сумма не совпала' if wrong_amount else ''})
    if not created:
        return payment
    if wrong_amount:
        notify_many(site_admins(), Category.FUNDS, 'Платёж требует проверки', f'{payment.title} · сумма не совпала', reverse('payments-check'))
        return payment
    if answer.status == 'paid' and payment.status in (Payment.Status.NEW, Payment.Status.FAILED):
        payment.status, payment.paid_at, payment.reference = Payment.Status.PAID, timezone.now(), answer.reference
        payment.save(update_fields=['status', 'paid_at', 'reference'])
        on_paid(payment)
    elif answer.status == 'failed' and payment.status == Payment.Status.NEW:
        payment.status = Payment.Status.FAILED
        payment.save(update_fields=['status'])
    elif answer.status == 'refunded' and payment.status == Payment.Status.PAID:
        payment.status = Payment.Status.REFUNDED
        payment.save(update_fields=['status'])
        Refund.objects.update_or_create(payment=payment, defaults={'status': Refund.Status.DONE})
        on_refunded(payment)
    return payment


def fund_shelter(fund):
    return fund.shelter or (fund.animal.shelter if fund.animal else None)


def record_finance(payment, kind, note):
    from crm.models import FinanceEntry
    if payment.fund_id and (shelter := fund_shelter(payment.fund)):
        FinanceEntry.objects.create(shelter=shelter, kind=kind, category=FinanceEntry.Category.DONATION, amount=payment.amount,
                                    day=timezone.localdate(), comment=f'{note}: {payment.title}'[:255], payment=payment)


def on_paid(payment):
    url = reverse('payment', args=[payment.pk])
    notify_user(payment.user, Category.FUNDS, 'Оплата подтверждена', f'{payment.title} · {payment.amount} сом.', url)
    if payment.fund_id:
        record_finance(payment, 'income', 'Пожертвование')
        notify_user(payment.fund.author, Category.FUNDS, 'Новое пожертвование', f'{payment.fund.title} · {payment.amount} сом.',
                    reverse('fund', args=[payment.fund_id]))
    elif payment.order_id:
        from market.orders import order_paid
        if not order_paid(payment.order_id, payment):
            # Заказ отменили, пока шла оплата, или его уже оплатили: деньги нужно вернуть.
            request_refund(payment, 'Заказ уже закрыт, а оплата прошла.')
    else:
        payment.gift.activate()


def on_refunded(payment):
    notify_user(payment.user, Category.FUNDS, 'Деньги возвращены', f'{payment.title} · {payment.amount} сом.', reverse('payment', args=[payment.pk]))
    if payment.fund_id:
        record_finance(payment, 'expense', 'Возврат')
    elif payment.order_id:
        from market.orders import order_refunded
        order_refunded(payment)
    else:
        payment.gift.cancel()


def can_refund(payment):
    """Вернуть можно оплаченный платёж за последние 14 дней, если подарочный сертификат ещё не потратили."""
    if payment.status != Payment.Status.PAID or hasattr(payment, 'refund') or payment.paid_at < timezone.now() - timedelta(days=14):
        return False
    if payment.gift_id:
        return payment.gift.balance == payment.gift.amount
    return not payment.order_id or payment.order.status == 'paid'


def request_refund(payment, reason):
    row, created = Refund.objects.get_or_create(payment=payment, defaults={'reason': reason})
    if created:
        notify_many(site_admins(), Category.FUNDS, 'Запрос на возврат', f'{payment.title} · {payment.amount} сом.', reverse('payments-check'))
    return row


def approve_refund(refund_id, admin):
    """Отправить возврат в платёжную систему. Повторное нажатие второй раз ничего не отправит."""
    with transaction.atomic():
        row = Refund.objects.select_for_update().select_related('payment').get(pk=refund_id)
        if row.status != Refund.Status.REQUESTED or row.payment.status != Payment.Status.PAID:
            return
        gift = row.payment.gift
        if gift and gift.balance != gift.amount:
            raise ProviderError('Сертификат уже потратили')
        row.status, row.reviewed_by = Refund.Status.SENT, admin
        row.save(update_fields=['status', 'reviewed_by'])
        if gift:
            gift.cancel()  # Пока идёт возврат, сертификатом нельзя заплатить.
    try:
        answer = PROVIDERS[row.payment.provider].refund(row.payment)
    except ProviderError:
        Refund.objects.filter(pk=row.pk, status=Refund.Status.SENT).update(status=Refund.Status.REQUESTED)
        if row.payment.gift_id:
            row.payment.gift.activate()
        raise
    if answer:
        apply_answer(row.payment_id, answer)


def reconcile(payment):
    """Сверка: спросить платёжную систему о платеже, по которому не пришёл ответ."""
    answer = PROVIDERS[payment.provider].check(payment)
    return apply_answer(payment.pk, answer) if answer else payment


def waiting_payments():
    """Платежи и возвраты, по которым ответа нет больше 10 минут."""
    now = timezone.now()
    return Payment.objects.filter(Q(status=Payment.Status.NEW) | Q(status=Payment.Status.PAID, refund__status=Refund.Status.SENT),
                                  created_at__gt=now - timedelta(days=30), created_at__lt=now - timedelta(minutes=10))
