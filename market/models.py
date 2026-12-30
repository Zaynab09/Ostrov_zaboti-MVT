import secrets
from decimal import Decimal

from django.db import models
from django.utils import timezone
from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator



class Category(models.Model):
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True, null= True)

    def __str__(self):
        return self.name


class Product(models.Model):
    title = models.CharField(max_length=200)
    price = models.DecimalField(max_digits=12, decimal_places=2)
    description = models.TextField(blank=True, null=True)
    image = models.ImageField(upload_to='product_image/', blank=True, null=True)
    created_at = models.DateField(auto_now=True)
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name='product_category')
    is_active = models.BooleanField(default=True)
    # Пустое значение: остаток не учитывается, товар всегда в наличии.
    stock = models.PositiveIntegerField(null=True, blank=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='product_owner')

    def __str__(self):
        return f'{self.title} ({self.price})'

    @property
    def in_stock(self):
        return self.stock is None or self.stock > 0


class Cart(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='cart')
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'Корзина пользователя {self.user.username}'


class CartItem(models.Model):
    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    quantity = models.PositiveIntegerField(default=1)

    class Meta:
        unique_together = ('cart', 'product')

    @property
    def subtotal(self):
        return self.product.price * self.quantity

    def __str__(self):
        return f'{self.product.title} ({self.quantity} шт.)'

class Order(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'Ожидает оплаты'
        PAID = 'paid', 'Оплачен'
        SHIPPED = 'shipped', 'Передан в доставку'
        DELIVERED = 'delivered', 'Доставлен'
        CANCELLED = 'cancelled', 'Отменён'

    class PaymentMethod(models.TextChoices):
        CARD = 'card', 'Банковская карта / Корти Милли'
        WALLET = 'wallet', 'Электронный кошелёк'
        CASH = 'cash', 'Наличными курьеру'

    payment_method = models.CharField(max_length=10, choices=PaymentMethod.choices, default=PaymentMethod.CASH)
    demo_payment = models.BooleanField(default=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='orders')
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    phone = models.CharField(max_length=20)
    address = models.TextField()
    # Сумма к оплате после всех скидок.
    total_price = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    promo = models.ForeignKey('PromoCode', null=True, blank=True, on_delete=models.SET_NULL, related_name='orders')
    promo_discount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    points_used = models.PositiveIntegerField(default=0)
    gift = models.ForeignKey('GiftCard', null=True, blank=True, on_delete=models.SET_NULL, related_name='orders')
    gift_used = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    shelter = models.ForeignKey('animals.Shelter', null=True, blank=True, on_delete=models.SET_NULL, related_name='gift_orders')
    tracking_number = models.CharField(max_length=60, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'Заказ #{self.id} — {self.user.username}'


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    quantity = models.PositiveIntegerField(default=1)
    price = models.DecimalField(max_digits=12, decimal_places=2)

    @property
    def subtotal(self):
        return self.price * self.quantity

    def __str__(self):
        return f'{self.product.title} x {self.quantity}'


class Review(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='reviews')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='review_user')
    rating = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    comment = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('product', 'user')
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.product.title} — {self.rating}★ ({self.user.username})'


class Favorite(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='favorites')
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='favorited_by')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'product')
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.user.username} -> {self.product.title}'


class OrderEvent(models.Model):
    """История заказа: из неё собирается отслеживание доставки."""

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='events')
    status = models.CharField(max_length=20, choices=Order.Status.choices)
    comment = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at', 'pk']


class StockMove(models.Model):
    """Каждое изменение остатка: приход, продажа, возврат или списание."""

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='moves')
    change = models.IntegerField()
    comment = models.CharField(max_length=200, blank=True)
    order = models.ForeignKey(Order, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']


class PromoCode(models.Model):
    code = models.CharField(max_length=30, unique=True)
    percent = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(90)])
    min_total = models.DecimalField(max_digits=10, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    starts_on = models.DateField(default=timezone.localdate)
    ends_on = models.DateField()
    max_uses = models.PositiveIntegerField(default=100)
    used = models.PositiveIntegerField(default=0, editable=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['-ends_on']

    def __str__(self):
        return self.code

    def works(self, total):
        return (self.is_active and self.starts_on <= timezone.localdate() <= self.ends_on and self.used < self.max_uses
                and total >= self.min_total)


class LoyaltyMove(models.Model):
    """Начисление и списание бонусных баллов. Баланс равен сумме всех строк."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='loyalty')
    points = models.IntegerField()
    order = models.ForeignKey(Order, null=True, blank=True, on_delete=models.SET_NULL, related_name='loyalty')
    reason = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']


def gift_code():
    letters = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'
    return '-'.join(''.join(secrets.choice(letters) for _ in range(4)) for _ in range(4))


class GiftCard(models.Model):
    class Status(models.TextChoices):
        NEW = 'new', 'Ожидает оплаты'
        ACTIVE = 'active', 'Действует'
        CANCELLED = 'cancelled', 'Отменён'

    code = models.CharField(max_length=20, unique=True, default=gift_code, editable=False)
    buyer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='gift_cards')
    amount = models.DecimalField(max_digits=8, decimal_places=2, validators=[MinValueValidator(Decimal('10')), MaxValueValidator(Decimal('5000'))])
    balance = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    message = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.NEW)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def activate(self):
        self.status, self.balance = self.Status.ACTIVE, self.amount
        self.save(update_fields=['status', 'balance'])

    def cancel(self):
        self.status, self.balance = self.Status.CANCELLED, 0
        self.save(update_fields=['status', 'balance'])


class RegularDelivery(models.Model):
    """Повторять заказ каждые несколько недель. Товары берутся из исходного заказа."""

    class Interval(models.IntegerChoices):
        WEEK = 7, 'Каждую неделю'
        TWO_WEEKS = 14, 'Раз в две недели'
        MONTH = 28, 'Раз в четыре недели'

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='regular_deliveries')
    order = models.OneToOneField(Order, on_delete=models.CASCADE, related_name='regular')
    interval = models.PositiveSmallIntegerField(choices=Interval.choices, default=Interval.MONTH)
    next_on = models.DateField()
    is_active = models.BooleanField(default=True)
