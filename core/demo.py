"""Учебные записи для новых разделов. Вызывается командой demo_accounts."""
from datetime import timedelta

from django.utils import timezone

from aftercare.service import start_followup
from animals.models import Animal, FosterApplication
from crm.models import FinanceEntry, Intake, Supply
from market.models import Product, PromoCode
from messenger.service import open_conversation
from payments.models import Fund


def seed_sections(shelter, users):
    today = timezone.localdate()
    if shelter.capacity is None:
        shelter.capacity = 12
        shelter.save(update_fields=['capacity'])

    Fund.objects.get_or_create(title='Тёплые вольеры к зиме', author=users['shelter'], defaults={
        'kind': 'shelter', 'shelter': shelter, 'goal': 5000, 'start_amount': 3750, 'status': 'active',
        'description': 'Собираем на утепление вольеров и новые лежанки.\n\nДемонстрационный сбор.'})

    for kind, name, unit, quantity, minimum in (('food', 'Сухой корм для собак', 'кг', 40, 15), ('food', 'Корм для кошек', 'кг', 4, 5),
                                                ('medicine', 'Средство от блох', 'шт.', 9, 3)):
        Supply.objects.get_or_create(shelter=shelter, name=name, defaults={'kind': kind, 'unit': unit, 'quantity': quantity, 'minimum': minimum})
    for kind, category, amount, comment in (('income', 'donation', 900, 'Пожертвования наличными'), ('expense', 'food', 420, 'Корм на месяц'),
                                            ('expense', 'medicine', 180, 'Прививки')):
        FinanceEntry.objects.get_or_create(shelter=shelter, comment=comment, defaults={
            'kind': kind, 'category': category, 'amount': amount, 'day': today})

    animal = Animal.objects.filter(shelter=shelter).order_by('pk').first()
    if animal and not animal.intakes.exists():
        Intake.objects.create(shelter=shelter, animal=animal, arrived_on=today - timedelta(days=20), condition='Спокойный, ел с аппетитом.')
    adopted = Animal.objects.filter(shelter=shelter, status=Animal.Status.ADOPTED).first()
    if adopted:
        row, _ = FosterApplication.objects.get_or_create(user=users['user'], animal=adopted, defaults={
            'phone': '+992000000004', 'address': 'Душанбе', 'status': 'approved', 'reviewed_at': timezone.now()})
        if row.status == 'approved':
            start_followup(row)

    PromoCode.objects.get_or_create(code='LAPA10', defaults={'percent': 10, 'ends_on': today + timedelta(days=60)})
    for product in Product.objects.filter(stock=None).order_by('pk')[:2]:
        product.stock = 20
        product.save(update_fields=['stock'])

    chat = open_conversation('shelter', shelter.pk, users['user'])
    if not chat.messages.exists():
        chat.messages.create(author=users['user'], text='Здравствуйте! Можно прийти познакомиться с Бруно в субботу?')
        chat.messages.create(author=users['shelter'], text='Здравствуйте! Да, ждём вас после десяти утра.')
