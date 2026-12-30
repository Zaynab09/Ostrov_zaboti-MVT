"""Сборы, которые раньше хранились в анкетах животных, переносятся в раздел «Сборы»."""
from django.db import migrations


def copy_funds(apps, schema_editor):
    Animal, Fund = apps.get_model('animals', 'Animal'), apps.get_model('payments', 'Fund')
    for animal in Animal.objects.filter(target_amount__gte=1):
        Fund.objects.create(title=f'{animal.name}: лечение и уход', description=animal.health_status or animal.description, animal=animal,
                            author_id=animal.added_by_id, goal=animal.target_amount, start_amount=animal.collected_amount,
                            status='active' if animal.status != 'adopted' else 'closed')


class Migration(migrations.Migration):
    dependencies = [('payments', '0001_initial'), ('animals', '0004_fosterapplication_reviewed_at_lostfound_show_phone_and_more')]
    operations = [migrations.RunPython(copy_funds, migrations.RunPython.noop)]
