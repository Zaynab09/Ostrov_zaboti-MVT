"""Правила заказов: остатки, скидки, оплата, отмена и баллы."""
from decimal import ROUND_DOWN, Decimal

from django.db import transaction
from django.db.models import F, Sum
from django.urls import reverse

from accounts.models import User
from core.i18n import tr
from notifications.models import Category
from notifications.service import notify_many, notify_user
from .models import GiftCard, LoyaltyMove, Order, OrderEvent, OrderItem, Product, PromoCode, StockMove

POINT_PRICE = 10  # За каждые 10 сомони доставленного заказа начисляется 1 балл.
POINTS_LIMIT = Decimal('0.3')  # Баллами можно оплатить до 30% заказа. Один балл равен 1 сомони.


class OrderError(Exception):
    def __init__(self, text, details=''):
        super().__init__(f'{tr(text)} {details}'.strip())


def points_balance(user):
    return user.loyalty.aggregate(total=Sum('points'))['total'] or 0


def move_stock(product_id, change, comment, user=None, order=None):
    """Изменить остаток. Возвращает False, если товара не хватает."""
    rows = Product.objects.filter(pk=product_id, stock__isnull=False)
    if not rows.exists():
        return True
    if change < 0:
        rows = rows.filter(stock__gte=-change)
    if not rows.update(stock=F('stock') + change):
        return False
    StockMove.objects.create(product_id=product_id, change=change, comment=comment, user=user, order=order)
    return True


def money(value):
    return value.quantize(Decimal('0.01'), rounding=ROUND_DOWN)


def add_event(order, comment=''):
    OrderEvent.objects.create(order=order, status=order.status, comment=comment)


@transaction.atomic
def place_order(order, items, *, promo_code='', use_points=False, gift_code=''):
    """Оформить заказ. items: список пар (товар, количество). При ошибке не сохраняется ничего."""
    gone = [product.title for product, _ in items if not product.is_active]
    if gone:
        raise OrderError('Товар больше недоступен:', ', '.join(gone))
    left = sum(product.price * number for product, number in items)

    if promo_code:
        promo = PromoCode.objects.select_for_update().filter(code__iexact=promo_code).first()
        if promo is None or not promo.works(left):
            raise OrderError('Промокод не действует для этого заказа.')
        order.promo, order.promo_discount = promo, money(left * promo.percent / 100)
        left -= order.promo_discount
        PromoCode.objects.filter(pk=promo.pk).update(used=F('used') + 1)
    if use_points:
        # Блокировка пользователя не даёт потратить одни и те же баллы дважды.
        User.objects.select_for_update().get(pk=order.user_id)
        order.points_used = max(0, min(points_balance(order.user), int(left * POINTS_LIMIT)))
        left -= order.points_used
    if gift_code:
        gift = GiftCard.objects.select_for_update().filter(code__iexact=gift_code, status=GiftCard.Status.ACTIVE, balance__gt=0).first()
        if gift is None:
            raise OrderError('Подарочный сертификат не найден или уже потрачен.')
        order.gift, order.gift_used = gift, min(gift.balance, left)
        left -= order.gift_used
        GiftCard.objects.filter(pk=gift.pk).update(balance=F('balance') - order.gift_used)

    order.total_price = left
    if not left:
        order.status = Order.Status.PAID
    order.save()
    OrderItem.objects.bulk_create([OrderItem(order=order, product=product, quantity=number, price=product.price) for product, number in items])
    for product, number in items:
        if not move_stock(product.pk, -number, 'Продажа', order.user, order):
            raise OrderError('Не хватает товара на складе:', product.title)
    if order.points_used:
        LoyaltyMove.objects.create(user=order.user, points=-order.points_used, order=order, reason='Оплата заказа баллами')
    add_event(order)
    notify_user(order.user, Category.ORDERS, 'Заказ оформлен', f'Заказ №{order.pk} · {order.total_price} сом.', reverse('order', args=[order.pk]))
    return order


def give_back(order, comment):
    """Вернуть товар на склад, а баллы, промокод и сертификат покупателю."""
    for item in order.items.all():
        move_stock(item.product_id, item.quantity, comment, order=order)
    if order.points_used:
        LoyaltyMove.objects.create(user=order.user, points=order.points_used, order=order, reason='Возврат баллов')
    if order.promo_id:
        PromoCode.objects.filter(pk=order.promo_id, used__gt=0).update(used=F('used') - 1)
    if order.gift_id:
        GiftCard.objects.filter(pk=order.gift_id, status=GiftCard.Status.ACTIVE).update(balance=F('balance') + order.gift_used)


NEXT = {
    Order.Status.PENDING: (Order.Status.PAID, Order.Status.SHIPPED, Order.Status.CANCELLED),
    Order.Status.PAID: (Order.Status.SHIPPED, Order.Status.CANCELLED),
    Order.Status.SHIPPED: (Order.Status.DELIVERED, Order.Status.CANCELLED),
    Order.Status.DELIVERED: (),
    Order.Status.CANCELLED: (),
}


@transaction.atomic
def change_status(order_id, status, comment='', tracking=None):
    order = Order.objects.select_for_update().select_related('user', 'shelter').get(pk=order_id)
    if status != order.status and status not in NEXT[order.status]:
        raise OrderError('Такой статус сейчас поставить нельзя.')
    changed = status != order.status
    order.status = status
    if tracking is not None:
        order.tracking_number = tracking
    order.save(update_fields=['status', 'tracking_number'])
    if not changed and not comment:
        return order
    add_event(order, comment)
    if changed and status == Order.Status.CANCELLED:
        give_back(order, 'Отмена заказа')
        refund_paid(order)
    if changed and status == Order.Status.DELIVERED:
        points = int(order.total_price / POINT_PRICE)
        if points:
            LoyaltyMove.objects.create(user=order.user, points=points, order=order, reason='Баллы за заказ')
        if order.shelter_id:
            from volunteers.access import shelter_team
            notify_many(shelter_team(order.shelter_id), Category.ORDERS, 'Приюту привезли подарок', f'Заказ №{order.pk} · {order.shelter.name}',
                        reverse('crm-supplies', args=[order.shelter_id]))
    notify_user(order.user, Category.ORDERS, 'Новости заказа', f'Заказ №{order.pk} · {order.get_status_display()}\n{comment}'.strip(),
                reverse('order', args=[order.pk]))
    return order


def refund_paid(order):
    from payments.service import request_refund
    for payment in order.payments.filter(status='paid'):
        request_refund(payment, 'Заказ отменён.')


def order_paid(order_id, payment):
    """Отметить заказ оплаченным. False: заказ уже закрыт для оплаты."""
    order = Order.objects.select_for_update().get(pk=order_id)
    if order.status != Order.Status.PENDING or order.total_price != payment.amount:
        return False
    order.status, order.demo_payment = Order.Status.PAID, payment.is_demo
    order.save(update_fields=['status', 'demo_payment'])
    add_event(order)
    return True


def order_refunded(payment):
    """Деньги вернулись. Если заказ ещё не отправлен, он отменяется."""
    order = Order.objects.select_for_update().get(pk=payment.order_id)
    others = order.payments.filter(status='paid').exclude(pk=payment.pk).exists()
    if order.status == Order.Status.PAID and not others:
        order.status = Order.Status.CANCELLED
        order.save(update_fields=['status'])
        add_event(order, 'Деньги возвращены')
        give_back(order, 'Возврат денег')
