"""采购审批实时推送的 WebSocket 消费者。

只有主管理员（owner）可以建立连接；连接成功后加入
``purchase_notifications`` 分组，采购申请提交 / 修改 / 审批
时由 reports.purchases 广播 ``purchase_changed`` 消息。
"""

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from .center import role

GROUP_NAME = "purchase_notifications"


@database_sync_to_async
def is_owner(user):
    return user.is_authenticated and role(user) == "owner"


class PurchaseConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        user = self.scope.get("user")
        if user is None or not await is_owner(user):
            # 非主管理员：拒绝连接（前端只对老板发起连接）
            await self.close(code=4403)
            return
        await self.channel_layer.group_add(GROUP_NAME, self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        try:
            await self.channel_layer.group_discard(GROUP_NAME, self.channel_name)
        except Exception:
            pass

    async def purchase_changed(self, event):
        await self.send_json(
            {"type": "purchase_changed", "pending": event.get("pending", 0)}
        )
