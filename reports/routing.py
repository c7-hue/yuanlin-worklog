"""WebSocket URL 路由。"""

from django.urls import path

from .consumers import PurchaseConsumer

websocket_urlpatterns = [
    path("ws/purchases/", PurchaseConsumer.as_asgi()),
]
