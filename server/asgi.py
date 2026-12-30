"""Точка входа для обычных страниц и для WebSocket (чат)."""
import os

from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'server.settings')
pages = get_asgi_application()

# Модели можно импортировать только после запуска Django.
from channels.auth import AuthMiddlewareStack  # noqa: E402
from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402

from messenger.consumers import websocket_urls  # noqa: E402

application = ProtocolTypeRouter({
    'http': pages,
    'websocket': AuthMiddlewareStack(URLRouter(websocket_urls)),
})
