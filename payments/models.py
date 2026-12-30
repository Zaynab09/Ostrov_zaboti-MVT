import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q, Sum


class Fund(models.Model):
    """Сбор на лечение питомца или на содержание приюта. Деньги принимаются только после проверки."""

    class Kind(models.TextChoices):
        TREATMENT = 'treatment', 'Лечение'
        SHELTER = 'shelter', 'Содержание приюта'

    class Status(models.TextChoices):
        REVIEW = 'review', 'На проверке'
        ACTIVE = 'active', 'Идёт сбор'
        CLOSED = 'closed', 'Сбор завершён'
        REJECTED = 'rejected', 'Не одобрен'

    title = models.CharField(max_length=160)
    kind = models.CharField(max_length=12, choices=Kind.choices, default=Kind.TREATMENT)
    description = models.TextField(max_length=4000)
    animal = models.ForeignKey('animals.Animal', null=True, blank=True, on_delete=models.SET_NULL, related_name='funds')
    shelter = models.ForeignKey('animals.Shelter', null=True, blank=True, on_delete=models.SET_NULL, related_name='funds')
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='funds')
    goal = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal('1'))])
    # Помощь, которую отметили вручную до подключения оплаты.
    start_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, editable=False)
    photo = models.ImageField(upload_to='funds/', blank=True)
    proof = models.FileField(upload_to='private_funds/%Y/%m/', blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.REVIEW)
    review_comment = models.TextField(max_length=1000, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']

    def __str__(self):
        return self.title

    @property
    def paid(self):
        return self.payments.filter(status=Payment.Status.PAID)

    @property
    def collected(self):
        return self.start_amount + (self.paid.aggregate(total=Sum('amount'))['total'] or 0)

    @property
    def percent(self):
        return min(100, int(self.collected / self.goal * 100))

    @property
    def left(self):
        return max(Decimal(0), self.goal - self.collected)

    @property
    def people(self):
        """Участники: каждый аккаунт считается один раз, платёж гостя отдельно."""
        return self.paid.exclude(user=None).values('user').distinct().count() + self.paid.filter(user=None).count()

    @property
    def spent(self):
        return self.reports.aggregate(total=Sum('amount'))['total'] or 0


class FundReport(models.Model):
    """Документ о расходах или фотоотчёт."""

    fund = models.ForeignKey(Fund, on_delete=models.CASCADE, related_name='reports')
    title = models.CharField(max_length=160)
    text = models.TextField(max_length=3000, blank=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(Decimal('0.01'))])
    document = models.FileField(upload_to='private_funds/%Y/%m/', blank=True)
    photo = models.ImageField(upload_to='private_funds/%Y/%m/', blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']


class RecurringDonation(models.Model):
    class Interval(models.TextChoices):
        WEEK = 'week', 'Каждую неделю'
        MONTH = 'month', 'Каждый месяц'

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='recurring_donations')
    fund = models.ForeignKey(Fund, on_delete=models.CASCADE, related_name='recurring')
    amount = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal('1'))])
    interval = models.CharField(max_length=5, choices=Interval.choices)
    next_on = models.DateField()
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['user', 'fund'], name='unique_recurring_donation')]


class Payment(models.Model):
    """Один платёж. Статус меняет только подтверждённый ответ платёжной системы."""

    class Status(models.TextChoices):
        NEW = 'new', 'Ожидает оплаты'
        PAID = 'paid', 'Оплачен'
        FAILED = 'failed', 'Не прошёл'
        REFUNDED = 'refunded', 'Деньги возвращены'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='payments')
    title = models.CharField(max_length=200)
    fund = models.ForeignKey(Fund, null=True, blank=True, on_delete=models.PROTECT, related_name='payments')
    order = models.ForeignKey('market.Order', null=True, blank=True, on_delete=models.PROTECT, related_name='payments')
    gift = models.ForeignKey('market.GiftCard', null=True, blank=True, on_delete=models.PROTECT, related_name='payments')
    recurring = models.ForeignKey(RecurringDonation, null=True, blank=True, on_delete=models.SET_NULL, related_name='payments')
    amount = models.DecimalField(max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])
    hide_name = models.BooleanField(default=False)
    provider = models.CharField(max_length=10)
    # Номер операции на стороне платёжной системы.
    reference = models.CharField(max_length=100, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.NEW)
    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [models.CheckConstraint(name='payment_has_one_purpose', condition=(
            Q(fund__isnull=False, order__isnull=True, gift__isnull=True)
            | Q(fund__isnull=True, order__isnull=False, gift__isnull=True)
            | Q(fund__isnull=True, order__isnull=True, gift__isnull=False)))]

    @property
    def is_demo(self):
        return self.provider == 'demo'


class PaymentEvent(models.Model):
    """Каждый ответ платёжной системы. Уникальный ключ не даёт учесть один ответ дважды."""

    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name='events')
    key = models.CharField(max_length=200, unique=True)
    status = models.CharField(max_length=20)
    amount = models.DecimalField(max_digits=12, decimal_places=2, null=True)
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']


class Refund(models.Model):
    class Status(models.TextChoices):
        REQUESTED = 'requested', 'Ждёт решения'
        SENT = 'sent', 'Отправлен в платёжную систему'
        DONE = 'done', 'Деньги возвращены'
        REJECTED = 'rejected', 'Отклонён'

    payment = models.OneToOneField(Payment, on_delete=models.PROTECT, related_name='refund')
    reason = models.TextField(max_length=1000)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.REQUESTED)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
