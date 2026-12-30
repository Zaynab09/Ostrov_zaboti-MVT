"""WebSocket чата. Страница работает и без него: тогда сообщения отправляет обычная форма."""
from urllib.parse import urlsplit

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.urls import path

from .models import Block, Conversation
from .service import Refused, group, mark_seen, send_message


class ChatConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        self.user = self.scope['user']
        self.conversation = await self.find() if self.user.is_authenticated and self.same_site() else None
        if self.conversation is None:
            await self.close()
            return
        self.group = group(self.conversation.pk)
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.accept()

    def same_site(self):
        """Чужая страница не должна открыть чат от имени посетителя."""
        headers = dict(self.scope['headers'])
        origin = headers.get(b'origin', b'').decode('latin1')
        return urlsplit(origin).netloc == headers.get(b'host', b'').decode('latin1') != ''

    async def disconnect(self, code):
        if getattr(self, 'group', None):
            await self.channel_layer.group_discard(self.group, self.channel_name)

    async def receive_json(self, content, **kwargs):
        text = content.get('text') if isinstance(content, dict) else None
        if not isinstance(text, str):
            return
        # Доступ проверяем каждый раз: человека могли убрать из диалога, пока страница открыта.
        if not await self.is_member():
            await self.close()
            return
        try:
            await self.save(text)
        except Refused as error:
            await self.send_json({'error': str(error)})

    async def chat_message(self, event):
        if await self.can_see(event['message']['author']):
            await self.send_json({'message': event['message']})

    @database_sync_to_async
    def find(self):
        return Conversation.objects.filter(pk=self.scope['url_route']['kwargs']['pk'], members__user=self.user).first()

    @database_sync_to_async
    def is_member(self):
        self.user.refresh_from_db()
        return self.user.is_active and self.conversation.members.filter(user=self.user).exists()

    @database_sync_to_async
    def save(self, text):
        send_message(self.conversation, self.user, text)

    @database_sync_to_async
    def can_see(self, author):
        if not self.conversation.members.filter(user=self.user).exists() or Block.objects.filter(user=self.user, blocked__username=author).exists():
            return False
        mark_seen(self.conversation, self.user)
        return True


websocket_urls = [path('ws/messages/<int:pk>/', ChatConsumer.as_asgi())]
