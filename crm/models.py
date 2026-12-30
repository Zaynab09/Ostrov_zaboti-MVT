from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models


class Supply(models.Model):
    """Запас корма, лекарств или других вещей."""

    class Kind(models.TextChoices):
        FOOD = 'food', 'Корм'
        MEDICINE = 'medicine', 'Лекарства'
        OTHER = 'other', 'Другое'

    shelter = models.ForeignKey('animals.Shelter', on_delete=models.CASCADE, related_name='supplies')
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.FOOD)
    name = models.CharField(max_length=150)
    unit = models.CharField(max_length=20, default='кг')
    quantity = models.DecimalField(max_digits=9, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    minimum = models.DecimalField(max_digits=9, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    expires_on = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ['kind', 'name']

    @property
    def is_low(self):
        return self.minimum > 0 and self.quantity <= self.minimum


class SupplyMove(models.Model):
    supply = models.ForeignKey(Supply, on_delete=models.CASCADE, related_name='moves')
    change = models.DecimalField(max_digits=9, decimal_places=2)
    comment = models.CharField(max_length=200, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']


class Intake(models.Model):
    """Поступление животного в приют."""

    class Source(models.TextChoices):
        STREET = 'street', 'Найдено на улице'
        OWNER = 'owner', 'Передал владелец'
        SHELTER = 'shelter', 'Из другого приюта'
        RETURN = 'return', 'Вернули после пристройства'

    shelter = models.ForeignKey('animals.Shelter', on_delete=models.CASCADE, related_name='intakes')
    animal = models.ForeignKey('animals.Animal', on_delete=models.CASCADE, related_name='intakes')
    source = models.CharField(max_length=10, choices=Source.choices, default=Source.STREET)
    arrived_on = models.DateField()
    condition = models.TextField(max_length=2000, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='+')

    class Meta:
        ordering = ['-arrived_on', '-pk']


class AnimalDocument(models.Model):
    """Медицинский документ подопечного. Видят только сотрудники приюта."""

    class Kind(models.TextChoices):
        VACCINE = 'vaccine', 'Прививка'
        ANALYSIS = 'analysis', 'Анализы'
        EXAM = 'exam', 'Осмотр'
        OTHER = 'other', 'Другое'

    animal = models.ForeignKey('animals.Animal', on_delete=models.CASCADE, related_name='documents')
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.EXAM)
    title = models.CharField(max_length=160)
    text = models.TextField(max_length=3000, blank=True)
    document = models.FileField(upload_to='private_shelter/%Y/%m/', blank=True)
    day = models.DateField()

    class Meta:
        ordering = ['-day', '-pk']


class FinanceEntry(models.Model):
    class Kind(models.TextChoices):
        INCOME = 'income', 'Доход'
        EXPENSE = 'expense', 'Расход'

    class Category(models.TextChoices):
        DONATION = 'donation', 'Пожертвования'
        FOOD = 'food', 'Корм'
        MEDICINE = 'medicine', 'Лечение'
        RENT = 'rent', 'Аренда и коммунальные'
        SALARY = 'salary', 'Оплата труда'
        OTHER = 'other', 'Другое'

    shelter = models.ForeignKey('animals.Shelter', on_delete=models.CASCADE, related_name='finances')
    kind = models.CharField(max_length=8, choices=Kind.choices)
    category = models.CharField(max_length=10, choices=Category.choices, default=Category.OTHER)
    amount = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])
    day = models.DateField()
    comment = models.CharField(max_length=255, blank=True)
    # Записи об онлайн-платежах появляются сами, менять их вручную нельзя.
    payment = models.ForeignKey('payments.Payment', null=True, blank=True, on_delete=models.PROTECT, related_name='+')

    class Meta:
        ordering = ['-day', '-pk']
