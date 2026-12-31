from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST, require_safe


from .center import role
from .assignments import affected, refresh_assignments, schedule
from .models import Milestone, User


class Members(forms.ModelMultipleChoiceField):
    def label_from_instance(self, user):
        return f"{user.job_title or '成员'} · {user.name}（{user.username}）"


class MilestoneForm(forms.ModelForm):
    assignees = Members(
        queryset=User.objects.filter(is_active=True).order_by("job_title", "username"),
        required=False, widget=forms.CheckboxSelectMultiple, label="负责人（可多选）",
        help_text="含截止日共三个工作日，自动跳过周末。任一负责人确认完成，全员停止后续安排。留空仅展示在时间线。",
    )

    def clean_title(self):
        return " ".join(self.cleaned_data["title"].splitlines())

    def clean(self):
        data = super().clean()
        day = data.get("date")
        if day and data.get("assignees"):
            if day.weekday() > 4:
                self.add_error("date", "每周计划仅包含周一至周五，请为负责人选择工作日。")
            elif not 1901 <= day.year <= 9998:
                self.add_error("date", "请选择有效的计划日期。")
        return data

    class Meta:
        model = Milestone
        fields = ("title", "status", "date", "assignees", "details")
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "例如，首版手环样机完成测试"}),
            "date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "details": forms.Textarea(attrs={"rows": 5, "placeholder": "记录验收标准、关键进展或实际成果（选填）"}),
        }


@login_required
@require_safe
def timeline(request):
    status = request.GET.get("status", "")
    items = Milestone.objects.select_related("creator", "completed_by").prefetch_related("assignees")
    if status in Milestone.Status.values:
        items = items.filter(status=status)
    else:
        status = ""
    today = timezone.localdate()
    for entry in items:
        entry.days = schedule(entry.date, entry.completed_on) if entry.assignees.all() else []
        entry.link_day = next((day for day in entry.days if day >= today), None)
        if not entry.link_day and entry.days:
            entry.link_day = entry.days[-1]
    daily_ids = dict(request.user.daily_reports.filter(
        report_date__in=[entry.link_day for entry in items if entry.link_day]
    ).values_list("report_date", "pk"))
    for entry in items:
        entry.daily_id = daily_ids.get(entry.link_day)
    return render(request, "reports/milestones.html", {
        "items": items, "status": status, "choices": Milestone.Status.choices,
        "can_manage": role(request.user) == "owner",
    })


@login_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def edit(request, pk=None):
    if role(request.user) != "owner":
        raise PermissionDenied
    item = get_object_or_404(Milestone.objects.select_for_update(), pk=pk) if pk is not None else None
    previous = affected(item) if request.method == "POST" else set()
    form = MilestoneForm(request.POST if request.method == "POST" else None, instance=item)
    if form.is_valid():
        if item is None:
            form.instance.creator = request.user
        if form.instance.status != Milestone.Status.DONE:
            form.instance.completed_on = None
            form.instance.completed_by = None
        saved = form.save()
        refresh_assignments(previous | affected(saved))
        messages.success(request, "里程碑已更新。" if item else "里程碑已发布，团队成员可查看。")
        return redirect("milestones")
    return render(request, "reports/milestones.html", {"form": form, "item": item})


@login_required
@require_POST
@transaction.atomic
def delete(request, pk):
    if role(request.user) != "owner":
        raise PermissionDenied
    item = get_object_or_404(Milestone.objects.select_for_update(), pk=pk)
    previous = affected(item)
    item.delete()
    refresh_assignments(previous)
    messages.success(request, "里程碑已删除。")
    return redirect("milestones")


@login_required
@require_POST
@transaction.atomic
def complete(request, pk):
    item = get_object_or_404(Milestone.objects.select_for_update(), pk=pk)
    if not item.assignees.filter(pk=request.user.pk).exists():
        raise PermissionDenied
    if item.status != Milestone.Status.DONE:
        item.completed_on = timezone.localdate()
        item.completed_by = request.user
        item.status = Milestone.Status.DONE
        item.save(update_fields=["status", "completed_on", "completed_by"])
        refresh_assignments({(uid, day) for uid, day in affected(item) if day > item.completed_on})
        messages.success(request, "已确认完成，所有负责人的后续安排已移除。")
    return redirect("milestones")
