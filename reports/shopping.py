from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.db.models import Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .forms import ShoppingItemForm
from .models import ShoppingItem


@login_required
@never_cache
def summary(request):
    pending = ShoppingItem.objects.filter(status=ShoppingItem.Status.PENDING)
    if request.GET.get("include") != "items":
        return JsonResponse({"pending_count": pending.count()})

    items = [
        {
            "name": item.name,
            "specification": item.specification,
            "category": item.category,
            "quantity": item.quantity,
            "creator": item.created_by.name,
            "subtotal": item.subtotal_cents,
            "expected_date": item.expected_date,
            "edit_url": reverse("shopping_edit", args=[item.pk]),
        }
        for item in pending.select_related("created_by")
    ]
    return JsonResponse({"pending_count": len(items), "items": items})


@login_required
def index(request):
    status = request.GET.get("status", "pending")
    if status not in {"pending", "bought", "all"}:
        status = "pending"
    items = ShoppingItem.objects.select_related("created_by")
    if status != "all":
        items = items.filter(status=status)
    pending = ShoppingItem.objects.filter(status=ShoppingItem.Status.PENDING)
    context = {
        "items": items,
        "status": status,
        "pending_count": pending.count(),
        "bought_count": ShoppingItem.objects.filter(status=ShoppingItem.Status.BOUGHT).count(),
        "pending_cents": sum(item.subtotal_cents for item in pending),
        "pending_amount": f"{sum(item.subtotal_cents for item in pending) / 100:.2f}",
        "categories": ShoppingItem.objects.values_list("category", flat=True).distinct(),
    }
    return render(request, "reports/shopping_list.html", context)


@login_required
def edit(request, item_id=None):
    item = get_object_or_404(ShoppingItem, pk=item_id) if item_id else ShoppingItem()
    if request.method == "POST":
        form = ShoppingItemForm(request.POST, instance=item)
        if form.is_valid():
            shopping_item = form.save(commit=False)
            if not shopping_item.created_by_id:
                shopping_item.created_by = request.user
            shopping_item.save()
            messages.success(request, "待购记录已保存。")
            return redirect("shopping_list")
    else:
        form = ShoppingItemForm(instance=item)
    return render(
        request,
        "reports/shopping_form.html",
        {"form": form, "item": item if item_id else None},
    )


@login_required
@require_POST
def toggle(request, item_id):
    item = get_object_or_404(ShoppingItem, pk=item_id)
    if item.status == ShoppingItem.Status.PENDING:
        item.status = ShoppingItem.Status.BOUGHT
        item.bought_at = timezone.now()
    else:
        item.status = ShoppingItem.Status.PENDING
        item.bought_at = None
    item.save(update_fields=["status", "bought_at", "updated_at"])
    messages.success(request, f"已将“{item.name}”标记为{item.get_status_display()}。")
    return redirect("shopping_list")


@login_required
@require_POST
def delete(request, item_id):
    item = get_object_or_404(ShoppingItem, pk=item_id)
    item.delete()
    messages.success(request, "待购记录已删除。")
    return redirect("shopping_list")

