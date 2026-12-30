from django.core.management.base import BaseCommand, CommandError

from animals.models import Animal, LostFound
from finder import service, vision


class Command(BaseCommand):
    help = 'Подготовить поиск по фото для старых объявлений и анкет. Уведомления не отправляются.'

    def handle(self, *args, **options):
        if not vision.is_ready():
            raise CommandError('Сначала установите библиотеки: pip install -r requirements-ai.txt')
        done = 0
        for row in [*LostFound.objects.exclude(photo=''), *Animal.objects.exclude(photo='').exclude(photo=None)]:
            try:
                done += service.remember(row) is not None
            except OSError:
                self.stderr.write(f'Не удалось прочитать фото: {row}')
        self.stdout.write(self.style.SUCCESS(f'Готово, фотографий: {done}'))
