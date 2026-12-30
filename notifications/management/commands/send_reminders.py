from django.core.management.base import BaseCommand, CommandError

from notifications.tasks import send_digests, send_reminders


class Command(BaseCommand):
    help = 'Отправить напоминания. С --digest ещё и дневные письма. Для запуска без Celery Beat, например из cron.'

    def add_arguments(self, parser):
        parser.add_argument('--digest', action='store_true', help='Отправить дневные письма')

    def handle(self, *args, digest, **options):
        failed = send_reminders()
        if digest:
            send_digests()
        if failed:
            raise CommandError('Ошибка: ' + ', '.join(failed))
        self.stdout.write(self.style.SUCCESS('Напоминания проверены.'))
