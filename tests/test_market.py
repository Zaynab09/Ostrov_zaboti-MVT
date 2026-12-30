from django.core import mail
from django.test import override_settings

from market.models import CartItem, Category, Order, Product
from .base import SiteTest


@override_settings(MARKET_DEMO_PAYMENTS=True)
class MarketTests(SiteTest):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.manager = cls.make('seller', 'shopmanager')
        category = Category.objects.create(name='Корм')
        cls.product = Product.objects.create(title='Сухой корм', price='50.00', category=category, owner=cls.manager)
        cls.hidden = Product.objects.create(title='Старый корм', price='10', category=category, owner=cls.manager, is_active=False)

    def order(self, method='card'):
        self.post(f'/shop/{self.product.pk}/to-cart/', {'quantity': 2}, self.user)
        with self.captureOnCommitCallbacks(execute=True):
            self.post('/checkout/', {'phone': '900', 'address': 'Сино', 'payment_method': method})
        return Order.objects.latest('pk')

    def test_catalog_filters(self):
        self.assertContains(self.client.get('/shop/?q=СУХОЙ&min_price=10&max_price=60'), 'Сухой корм')
        self.assertNotContains(self.client.get('/shop/'), 'Старый корм')
        self.assertEqual(self.client.get('/shop/?min_price=abc&category=x&page=99').status_code, 200)
        self.assertEqual(self.client.get(f'/shop/{self.hidden.pk}/').status_code, 404)

    def test_cart(self):
        url = f'/shop/{self.product.pk}/to-cart/'
        self.post(url, {'quantity': 2}, self.user)
        self.post(url, {'quantity': 1})
        self.post(url, {'quantity': -5})
        item = CartItem.objects.get()
        self.assertEqual(item.quantity, 3)
        self.post(f'/cart/{item.pk}/update/', {'quantity': 1}, self.other, status=404)
        self.post(f'/cart/{item.pk}/update/', {'quantity': 0}, self.user)
        self.assertFalse(CartItem.objects.exists())

    def test_order_total_payment_and_email(self):
        order = self.order()
        self.assertEqual((order.total_price, order.items.get().quantity), (100, 2))
        self.assertFalse(CartItem.objects.exists())
        self.assertEqual(len(mail.outbox), 1)
        self.post(f'/orders/{order.pk}/pay/', {'method': 'card'}, self.other, status=404)
        page = self.post(f'/orders/{order.pk}/pay/', user=self.user).url
        order.refresh_from_db()
        self.assertEqual(order.status, 'pending', 'без ответа платёжной системы заказ не оплачен')
        self.post(page, {'result': 'paid'})
        self.post(f'/orders/{order.pk}/cancel/')
        order.refresh_from_db()
        self.assertEqual((order.status, order.demo_payment), ('paid', True))

    @override_settings(MARKET_DEMO_PAYMENTS=False, DEBUG=False)
    def test_demo_payment_can_be_disabled(self):
        order = self.order('cash')
        self.post(f'/orders/{order.pk}/pay/', {'method': 'card'}, status=403)

    def test_empty_cart_and_removed_product(self):
        self.as_user(self.user)
        self.assertRedirects(self.client.get('/checkout/'), '/cart/')
        self.post(f'/shop/{self.product.pk}/to-cart/')
        Product.objects.update(is_active=False)
        self.post('/checkout/', {'phone': '900', 'address': 'Сино', 'payment_method': 'cash'}, status=200)
        self.assertFalse(Order.objects.exists())

    def test_manager_rights(self):
        order = self.order()
        self.assertEqual(self.as_user(self.other).get(f'/orders/{order.pk}/').status_code, 404)
        self.post(f'/orders/{order.pk}/status/', {'status': 'shipped'}, status=403)
        self.post(f'/orders/{order.pk}/status/', {'status': 'shipped'}, self.manager)
        self.post(f'/shop/{self.product.pk}/delete/')
        self.product.refresh_from_db()
        self.assertFalse(self.product.is_active, 'товар из заказов снимается с продажи, а не удаляется')
        self.assertEqual(self.as_user(self.user).get('/shop/add/').status_code, 403)

    def test_review_once_and_favorite(self):
        url = f'/shop/{self.product.pk}/'
        self.post(url, {'rating': 4, 'comment': 'Хорошо'}, self.user)
        self.post(url, {'rating': 1}, status=403)
        self.post(url + 'favorite/')
        self.assertContains(self.client.get('/shop/?favorites=1'), 'Сухой корм')
