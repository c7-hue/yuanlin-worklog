"""WebSocket 推送测试：老板能连、非老板被拒、操作后广播 purchase_changed。"""
import asyncio

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.test import TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .consumers import GROUP_NAME
from .models import User
from .routing import websocket_urlpatterns

IN_MEMORY = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}


def application():
    # 绕过会话中间件，直接把用户塞进 scope，专注测试消费者逻辑
    return URLRouter(websocket_urlpatterns)


async def receive_with_timeout(layer, channel, timeout=5):
    return await asyncio.wait_for(layer.receive(channel), timeout)


@override_settings(CHANNEL_LAYERS=IN_MEMORY)
class PurchaseConsumerTests(TransactionTestCase):
    def setUp(self):
        self.owner = User.objects.create_superuser("ws-boss", password=None)
        self.employee = User.objects.create_user("ws-staff")

    def communicator(self, user):
        comm = WebsocketCommunicator(application(), "/ws/purchases/")
        comm.scope["user"] = user
        return comm

    async def test_owner_can_connect(self):
        comm = self.communicator(self.owner)
        connected, _ = await comm.connect()
        self.assertTrue(connected)
        await comm.disconnect()

    async def test_employee_is_rejected(self):
        comm = self.communicator(self.employee)
        connected, _ = await comm.connect()
        self.assertFalse(connected)

    async def test_anonymous_is_rejected(self):
        from django.contrib.auth.models import AnonymousUser

        comm = self.communicator(AnonymousUser())
        connected, _ = await comm.connect()
        self.assertFalse(connected)

    async def test_owner_receives_group_message(self):
        comm = self.communicator(self.owner)
        connected, _ = await comm.connect()
        self.assertTrue(connected)
        layer = get_channel_layer()
        await layer.group_send(GROUP_NAME, {"type": "purchase_changed", "pending": 3})
        message = await comm.receive_json_from(timeout=5)
        self.assertEqual(message, {"type": "purchase_changed", "pending": 3})
        await comm.disconnect()


@override_settings(CHANNEL_LAYERS=IN_MEMORY)
class PurchaseBroadcastTests(TransactionTestCase):
    """HTTP 接口（submit / update / decide）成功后应广播最新待审批数。"""

    def setUp(self):
        self.owner = User.objects.create_superuser("api-boss", password=None)
        self.employee = User.objects.create_user("api-buyer")
        self.url = reverse("purchase_api")
        self.payload = {
            "action": "submit", "due": str(timezone.localdate()),
            "items": [{"item": "模组", "price": 12800, "qty": 10}],
            "category": "硬件物料", "purpose": "组装样机", "reason": "验证信号",
        }
        layer = get_channel_layer()
        self.layer = layer
        self.channel = async_to_sync(layer.new_channel)()
        async_to_sync(layer.group_add)(GROUP_NAME, self.channel)

    def tearDown(self):
        async_to_sync(self.layer.group_discard)(GROUP_NAME, self.channel)

    def post(self, user, payload):
        self.client.force_login(user)
        return self.client.post(self.url, payload, content_type="application/json")

    def next_message(self):
        return async_to_sync(receive_with_timeout)(self.layer, self.channel)

    def test_submit_broadcasts_pending_count(self):
        response = self.post(self.employee, self.payload)
        self.assertEqual(response.status_code, 201)
        message = self.next_message()
        self.assertEqual(message["type"], "purchase_changed")
        self.assertEqual(message["pending"], 1)

    def test_update_broadcasts(self):
        key = self.post(self.employee, self.payload).json()["id"]
        self.next_message()  # 消费掉 submit 的消息
        response = self.post(self.employee, self.payload | {"action": "update", "id": key})
        self.assertEqual(response.status_code, 200)
        message = self.next_message()
        self.assertEqual(message["type"], "purchase_changed")
        self.assertEqual(message["pending"], 1)

    def test_decide_broadcasts_zero_pending(self):
        key = self.post(self.employee, self.payload).json()["id"]
        self.next_message()
        response = self.post(self.owner, {"action": "approved", "id": key})
        self.assertEqual(response.status_code, 200)
        message = self.next_message()
        self.assertEqual(message["type"], "purchase_changed")
        self.assertEqual(message["pending"], 0)

    def test_failed_decision_does_not_broadcast(self):
        key = self.post(self.employee, self.payload).json()["id"]
        self.next_message()
        # 已批准的申请再次审批返回 409，不应再广播
        self.assertEqual(self.post(self.owner, {"action": "approved", "id": key}).status_code, 200)
        self.next_message()
        response = self.post(self.owner, {"action": "approved", "id": key})
        self.assertEqual(response.status_code, 409)
        with self.assertRaises(asyncio.TimeoutError):
            async_to_sync(receive_with_timeout)(self.layer, self.channel, timeout=0.3)
