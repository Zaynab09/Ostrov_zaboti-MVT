from datetime import timedelta

from django.test import override_settings
from django.utils import timezone

from market.models import CartItem, Category, GiftCard, LoyaltyMove, Order, Product, PromoCode, RegularDelivery
from market.orders import points_balance
from notifications.tasks import send_reminders
from .base import SiteTest


@override_settings(MARKET_DEMO_PAYMENTS=True)
class ShopExtrasTests(SiteTest):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.manager = cls.make('seller', 'shopmanager')
        cls.product = Product.objects.create(title='Корм', price=100, stock=5, owner=cls.manager, category=Category.objects.create(name='Еда'))

    def buy(self, quantity=1, status=302, **data):
        self.as_user(self.user)
        CartItem.objects.all().delete()
        self.post(f'/shop/{self.product.pk}/to-cart/', {'quantity': quantity})
        self.post('/checkout/', {'phone': '900', 'address': 'Сино', 'payment_method': 'cash', **data}, status=status)
        return Order.objects.order_by('pk').last()

    def stock(self):
        self.product.refresh_from_db()
        return self.product.stock

    def status(self, order, status, **data):
        self.post(f'/orders/{order.pk}/status/', {'status': status, **data}, self.manager)
        order.refresh_from_db()

    def test_stock(self):
        order = self.buy(3)
        self.assertEqual(self.stock(), 2)
        self.assertEqual(self.buy(3, status=200), order, 'на складе осталось только два')
        self.post(f'/orders/{order.pk}/cancel/')
        self.assertEqual(self.stock(), 5)
        self.post(f'/shop/{self.product.pk}/stock/', {'change': -9}, self.manager, status=200)
        self.post(f'/shop/{self.product.pk}/stock/', {'change': 4})
        self.assertEqual(self.stock(), 9)

    def test_promo_code(self):
        today = timezone.localdate()
        promo = PromoCode.objects.create(code='LAPA', percent=10, ends_on=today, max_uses=1)
        self.buy(status=200, promo_code='нет')
        order = self.buy(promo_code='lapa')
        self.assertEqual((order.total_price, order.promo_discount), (90, 10))
        self.buy(status=200, promo_code='LAPA')
        self.post(f'/orders/{order.pk}/cancel/')
        promo.refresh_from_db()
        self.assertEqual(promo.used, 0)

    def test_points(self):
        LoyaltyMove.objects.create(user=self.user, points=50, reason='x')
        order = self.buy(use_points='on')
        self.assertEqual((order.points_used, order.total_price, points_balance(self.user)), (30, 70, 20))
        self.status(order, 'shipped', tracking_number='TJ1', comment='Едет')
        self.assertContains(self.as_user(self.user).get(f'/orders/{order.pk}/'), 'TJ1')
        self.status(order, 'delivered')
        self.assertEqual(points_balance(self.user), 27)
        self.status(order, 'pending')
        self.assertEqual(order.status, 'delivered')

    def test_gift_card(self):
        self.post(self.post('/shop/bonuses/', {'amount': 150}, self.user).url, {'result': 'paid'})
        gift = GiftCard.objects.get()
        self.assertEqual(gift.balance, 150)
        order = self.buy(gift_code=gift.code)
        self.assertEqual((order.total_price, order.status), (0, 'paid'))
        self.assertEqual(self.buy(gift_code=gift.code).total_price, 50)
        self.assertEqual(self.as_user(self.other).get(f'/shop/gifts/{gift.pk}/').status_code, 404)
        self.buy(status=200, gift_code=gift.code)

    def test_cancelled_paid_order_asks_for_refund(self):
        order = self.buy()
        self.post(self.post(f'/orders/{order.pk}/pay/').url, {'result': 'paid'})
        self.status(order, 'cancelled')
        refund = order.payments.get().refund
        self.post(f'/payments/refunds/{refund.pk}/', {'decision': 'approve'}, self.admin)
        self.assertEqual((order.payments.get().status, self.stock()), ('refunded', 5))

    def test_repeat_regular_shelter_and_compare(self):
        order = self.buy(2, shelter=self.shelter.pk, address='')
        self.assertIn('Душанбе', order.address)
        self.post(f'/orders/{order.pk}/repeat/')
        self.assertEqual(CartItem.objects.get().quantity, 2)
        self.post(f'/orders/{order.pk}/regular/', {'interval': 7})
        RegularDelivery.objects.update(next_on=timezone.localdate())
        self.assertEqual(send_reminders(), [])
        self.assertEqual((Order.objects.count(), self.stock()), (2, 1))
        RegularDelivery.objects.update(next_on=timezone.localdate() - timedelta(days=1))
        send_reminders()
        self.assertEqual((Order.objects.count(), self.stock()), (2, 1), 'товара не хватило, заказ не создан')
        self.assertTrue(self.user.notifications.filter(title='Регулярная доставка не оформлена').exists())
        self.post(f'/shop/{self.product.pk}/compare/')
        self.assertContains(self.client.get('/shop/compare/'), 'Корм')
