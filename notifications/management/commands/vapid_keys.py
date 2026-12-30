import base64

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from django.core.management.base import BaseCommand


def text(data):
    return base64.urlsafe_b64encode(data).decode().rstrip('=')


class Command(BaseCommand):
    help = 'Создать ключи Web Push. Скопируйте две строки в .env.'

    def handle(self, *args, **options):
        key = ec.generate_private_key(ec.SECP256R1())
        public = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        self.stdout.write(f'VAPID_PUBLIC_KEY={text(public)}')
        self.stdout.write(f"VAPID_PRIVATE_KEY={text(key.private_numbers().private_value.to_bytes(32, 'big'))}")
