"""Employee purchase requests and one-time decisions by the principal administrator."""
import json
import logging
from datetime import date, timedelta

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .center import role
from .consumers import GROUP_NAME
from .models import PurchaseRequest

logger = logging.getLogger(__name__)


def notify_purchase_changed():
    """向老板端的 WebSocket 分组广播最新待审批数量；推送失败不影响主流程。"""
    try:
        layer = get_channel_layer()
        if layer is None:
            return
        pending = PurchaseRequest.objects.filter(status="pending").count()
        async_to_sync(layer.group_send)(
            GROUP_NAME, {"type": "purchase_changed", "pending": pending}
        )
    except Exception:
        logger.exception("采购变更推送失败")


def serialize(row):
    return {
        "id": str(row.pk), "applicant": str(row.applicant_id),
        "name": row.applicant.name, "dept": row.applicant.department,
        "submitted": row.submitted, "detail": row.detail, "cents": row.cents,
        "status": row.status, "reviewerName": row.reviewer.name if row.reviewer else "",
        "reviewed": row.reviewed, "note": row.note,
    }


def field(data, key, limit, optional=False):
    value = data.get(key, "")
    if not isinstance(value, str) or len(value) > limit or "\x00" in value:
        raise ValueError("内容格式或长度有误。")
    if not optional and not value.strip():
        raise ValueError("请完整填写必填项。")
    return value.strip()


def validated_detail(data):
    lines = data.get("items")
    if not isinstance(lines, list) or not 1 <= len(lines) <= 30:
        raise ValueError("每单请填写 1 至 30 项物品。")
    items, total = [], 0
    for line in lines:
        if not isinstance(line, dict):
            raise ValueError("明细格式错误。")
        qty, price = line.get("qty"), line.get("price")
        if type(qty) is not int or not 1 <= qty <= 99999:
            raise ValueError("数量必须是 1 至 99999 之间的整数。")
        if type(price) is not int or not 1 <= price <= 999999999:
            raise ValueError("请检查单价，金额应为正数且最多保留两位小数。")
        items.append({"item": field(line, "item", 100), "qty": qty, "price": price})
        total += price * qty
    if total > 99999999999:
        raise ValueError("申请总额超出范围。")
    try:
        due = date.fromisoformat(field(data, "due", 10))
    except ValueError:
        raise ValueError("请选择有效的采购时间。") from None
    if due < timezone.localdate() - timedelta(days=3):
        raise ValueError("采购时间不能早于三天前。")
    detail = {
        "items": items, "category": field(data, "category", 30),
        "purpose": field(data, "purpose", 1000), "reason": field(data, "reason", 1000),
        "vendor": field(data, "vendor", 200, optional=True), "due": due.isoformat(),
    }
    return detail, total


def submit(user, data):
    detail, total = validated_detail(data)
    record = PurchaseRequest.objects.create(applicant=user, detail=detail, cents=total)
    notify_purchase_changed()
    return JsonResponse({"id": str(record.pk)}, status=201)


def update(user, data):
    key = field(data, "id", 19)
    if not key.isascii() or not key.isdigit() or not 0 < int(key) < 2**63:
        raise ValueError("申请编号无效。")
    detail, total = validated_detail(data)
    with transaction.atomic():
        record = PurchaseRequest.objects.select_for_update().filter(pk=int(key)).first()
        if not record:
            return JsonResponse({"message": "采购申请不存在。"}, status=404)
        if record.status != "pending" and record.applicant_id != user.pk and role(user) != "owner":
            return JsonResponse(
                {"message": "已处理的申请只能由申请人重新提交。"}, status=403
            )
        record.detail = detail
        record.cents = total
        record.status = "pending"
        record.reviewer = None
        record.reviewed = None
        record.note = ""
        record.save()
    notify_purchase_changed()
    return JsonResponse({"id": str(record.pk)})


def decide(user, data):
    action = data.get("action")
    if action not in ("approved", "rejected", "returned"):
        raise ValueError("审批操作无效。")
    note = field(data, "note", 1000, optional=True)
    if not note and action != "approved":
        raise ValueError("退回或拒绝时必须说明原因。")
    key = field(data, "id", 19)
    if not key.isascii() or not key.isdigit() or not 0 < int(key) < 2**63:
        raise ValueError("申请编号无效。")
    # A single conditional update prevents concurrent decisions and self-approval.
    changed = PurchaseRequest.objects.filter(pk=int(key), status="pending").exclude(
        applicant=user
    ).update(status=action, reviewer=user, reviewed=timezone.now(), note=note)
    if not changed:
        return JsonResponse({"message": "申请已处理或不可审批，请刷新列表。"}, status=409)
    notify_purchase_changed()
    return JsonResponse({"ok": True})


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def api(request):
    owner = role(request.user) == "owner"
    if request.method == "GET":
        # 轻量计数(老板端自动刷新轮询用):只回待审批数量,不拉全量记录
        if request.GET.get("count"):
            pending = PurchaseRequest.objects.filter(status="pending").count()
            return JsonResponse({"pending": pending})
        records = PurchaseRequest.objects.select_related("applicant", "reviewer")
        return JsonResponse([serialize(row) for row in records], safe=False)
    try:
        data = json.loads(request.body)
    except (ValueError, RecursionError):
        data = None
    if not isinstance(data, dict):
        return JsonResponse({"message": "请求格式有误。"}, status=400)
    try:
        if data.get("action") == "submit":
            if owner:
                return JsonResponse({"message": "请由经办员工提交采购申请。"}, status=403)
            return submit(request.user, data)
        if data.get("action") == "update":
            return update(request.user, data)
        if not owner:
            return JsonResponse({"message": "仅主管理员可审批。"}, status=403)
        return decide(request.user, data)
    except ValueError as exc:
        return JsonResponse({"message": str(exc)}, status=400)
