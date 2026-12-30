import time

from django.core.management.base import BaseCommand, CommandError

from notifications.channels import telegram, telegram_ready
from notifications.models import NotificationSettings


def answer(chat, text):
    """Обработать сообщение боту и вернуть ответ."""
    command, _, code = text.strip().partition(' ')
    if command == '/stop':
        NotificationSettings.objects.filter(telegram_chat=chat).update(telegram_chat='')
        return 'Уведомления в Telegram отключены.'
    if command == '/start' and code:
        row = NotificationSettings.objects.filter(telegram_code=code).first()
        if row:
            row.telegram_chat, row.telegram_code, row.by_telegram = chat, '', True
            row.save(update_fields=['telegram_chat', 'telegram_code', 'by_telegram'])
            return 'Готово! Уведомления «Островка Заботы» будут приходить сюда. Отключить: /stop'
        return 'Ссылка устарела. Откройте настройки уведомлений на сайте и получите новую.'
    return 'Чтобы получать уведомления, откройте на сайте «Уведомления», «Настройки» и нажмите «Подключить Telegram».'


class Command(BaseCommand):
    help = 'Запустить бота, который связывает аккаунт с Telegram.'

    def handle(self, *args, **options):
        if not telegram_ready():
            raise CommandError('Добавьте TELEGRAM_BOT_TOKEN в .env.')
        self.stdout.write('Бот работает. Остановить: Ctrl+C')
        offset = 0
        try:
            while True:
                reply = telegram('getUpdates', timeout=40, offset=offset, **{'allowed_updates': ['message']})
                if not reply.get('ok'):
                    time.sleep(5)
                for update in reply.get('result', []):
                    offset = update['update_id'] + 1
                    message = update.get('message') or {}
                    # Привязка работает только в личной переписке с ботом.
                    if message.get('text') and message['chat']['type'] == 'private':
                        chat = str(message['chat']['id'])
                        telegram('sendMessage', chat_id=chat, text=answer(chat, message['text']))
                if not reply.get('result'):
                    time.sleep(2)
        except KeyboardInterrupt:
            pass
