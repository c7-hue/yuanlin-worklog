from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from .center import role
from .models import Milestone


class MilestoneForm(forms.ModelForm):
    class Meta:
        model = Milestone
        fields = ("title", "status", "date", "details")
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "例如，首版手环样机完成测试"}),
            "date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "details": forms.Textarea(attrs={"rows": 5, "placeholder": "记录验收标准、关键进展或实际成果（选填）"}),
        }


@login_required
@require_safe
def timeline(request):
    status = request.GET.get("status", "")
    items = Milestone.objects.select_related("creator")
    if status in Milestone.Status.values:
        items = items.filter(status=status)
    else:
        status = ""
    return render(request, "reports/milestones.html", {
        "items": items, "status": status, "choices": Milestone.Status.choices,
        "can_manage": role(request.user) == "owner",
    })


@login_required
@require_http_methods(["GET", "POST"])
def edit(request, pk=None):
    if role(request.user) != "owner":
        raise PermissionDenied
    item = get_object_or_404(Milestone, pk=pk) if pk is not None else None
    form = MilestoneForm(request.POST if request.method == "POST" else None, instance=item)
    if form.is_valid():
        if item is None:
            form.instance.creator = request.user
        form.save()
        messages.success(request, "里程碑已更新。" if item else "里程碑已发布，团队成员可查看。")
        return redirect("milestones")
    return render(request, "reports/milestones.html", {"form": form, "item": item})


@login_required
@require_POST
def delete(request, pk):
    if role(request.user) != "owner":
        raise PermissionDenied
    get_object_or_404(Milestone, pk=pk).delete()
    messages.success(request, "里程碑已删除。")
    return redirect("milestones")
