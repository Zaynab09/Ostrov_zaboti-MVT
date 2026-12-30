from django.core.management.base import BaseCommand

from payments.tasks import reconcile


class Command(BaseCommand):
    help = 'Сверить неподтверждённые платежи с платёжной системой. Для запуска без Celery Beat.'

    def handle(self, *args, **options):
        reconcile()
        self.stdout.write(self.style.SUCCESS('Сверка закончена.'))
