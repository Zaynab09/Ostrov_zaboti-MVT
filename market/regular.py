"""Регулярная доставка: в нужный день создаётся новый заказ с теми же товарами."""
from datetime import timedelta

from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from notifications.models import Category
from notifications.service import notify_user
from .models import Order, RegularDelivery
from .orders import OrderError, place_order


def create_due_orders():
    today = timezone.localdate()
    for pk in RegularDelivery.objects.filter(is_active=True, next_on__lte=today).values_list('pk', flat=True):
        create_order(pk, today)


@transaction.atomic
def create_order(pk, today):
    row = RegularDelivery.objects.select_for_update().select_related('order', 'user').get(pk=pk)
    if not row.is_active or row.next_on > today:
        return
    while row.next_on <= today:
        row.next_on += timedelta(days=row.interval)
    row.save(update_fields=['next_on'])
    old = row.order
    try:
        with transaction.atomic():
            place_order(Order(user=row.user, phone=old.phone, address=old.address, payment_method=old.payment_method, shelter=old.shelter),
                        [(item.product, item.quantity) for item in old.items.select_related('product')])
    except OrderError as error:
        notify_user(row.user, Category.ORDERS, 'Регулярная доставка не оформлена', str(error), reverse('order', args=[old.pk]))
