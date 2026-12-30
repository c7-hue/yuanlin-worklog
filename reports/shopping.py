from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .forms import ShoppingItemForm
from .models import ShoppingItem


def list_status(request):
    value = request.GET.get("status")
    return value if value in {"pending", "bought", "all"} else "pending"


def center_url(status):
    return reverse("center", query={"shopping": status}, fragment="budget")


@login_required
@require_GET
def index(request):
    # Keep old bookmarks working without a second list page.
    return redirect(center_url(list_status(request)))


@login_required
@never_cache
@require_GET
def summary(request):
    records = ShoppingItem.objects.all()
    pending = records.filter(status=ShoppingItem.Status.PENDING)
    if request.GET.get("include") != "items":
        return JsonResponse({"pending_count": pending.count()})

    status = list_status(request)
    selected = records if status == "all" else records.filter(status=status)
    query = {"status": status} if status != "pending" else None
    items = [
        {
            "id": str(item.pk),
            "name": item.name,
            "specification": item.specification,
            "category": item.category,
            "quantity": item.quantity,
            "creator": item.created_by.name,
            "unit_price": item.estimated_price_cents,
            "subtotal": item.subtotal_cents,
            "expected_date": item.expected_date,
            "notes": item.notes,
            "status": item.status,
            "edit_url": reverse("shopping_edit", args=[item.pk], query=query),
            "toggle_url": reverse("shopping_toggle", args=[item.pk]),
            "delete_url": reverse("shopping_delete", args=[item.pk]),
        }
        for item in selected.select_related("created_by")
    ]
    return JsonResponse({"pending_count": len(items) if status == "pending" else pending.count(), "items": items})


@login_required
def edit(request, item_id=None):
    item = get_object_or_404(ShoppingItem, pk=item_id) if item_id else ShoppingItem()
    return_url = center_url(list_status(request))
    if request.method == "POST":
        form = ShoppingItemForm(request.POST, instance=item)
        if form.is_valid():
            shopping_item = form.save(commit=False)
            if not shopping_item.created_by_id:
                shopping_item.created_by = request.user
            shopping_item.save()
            messages.success(request, "待购记录已保存。")
            return redirect(return_url)
    else:
        form = ShoppingItemForm(instance=item)
    return render(
        request,
        "reports/shopping_form.html",
        {"form": form, "item": item if item_id else None, "return_url": return_url},
    )


@login_required
@require_POST
def toggle(request, item_id):
    item = get_object_or_404(ShoppingItem, pk=item_id)
    target = request.POST.get("status")
    if target is None:
        target = ShoppingItem.Status.BOUGHT if item.status == ShoppingItem.Status.PENDING else ShoppingItem.Status.PENDING
    if target not in ShoppingItem.Status.values:
        return JsonResponse({"message": "购买状态无效。"}, status=400)
    if target != item.status:
        item.status = target
        item.bought_at = timezone.now() if target == ShoppingItem.Status.BOUGHT else None
        item.save(update_fields=["status", "bought_at", "updated_at"])
    if request.headers.get("Accept") == "application/json":
        return JsonResponse({"status": item.status})
    messages.success(request, f"已将“{item.name}”标记为{item.get_status_display()}。")
    return redirect(center_url(list_status(request)))


@login_required
@require_POST
def delete(request, item_id):
    item = get_object_or_404(ShoppingItem, pk=item_id)
    item.delete()
    if request.headers.get("Accept") == "application/json":
        return JsonResponse({"deleted": True})
    messages.success(request, "待购记录已删除。")
    return redirect(center_url(list_status(request)))

