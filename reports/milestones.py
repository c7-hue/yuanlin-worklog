from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from .center import role
from django.db import transaction

from .assignments import refresh_assignments
from .models import Milestone, User


class Members(forms.ModelMultipleChoiceField):
    def label_from_instance(self, user):
        return f"{user.job_title or '成员'} · {user.name}（{user.username}）"


class MilestoneForm(forms.ModelForm):
    assignees = Members(
        queryset=User.objects.filter(is_active=True).order_by("job_title", "username"),
        required=False, widget=forms.CheckboxSelectMultiple, label="负责人（可多选）",
        help_text="按所选日期同步到每位负责人的日报和每周计划。留空仅展示在时间线。",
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
    items = Milestone.objects.select_related("creator").prefetch_related("assignees")
    if status in Milestone.Status.values:
        items = items.filter(status=status)
    else:
        status = ""
    daily_ids = dict(request.user.daily_reports.filter(report_date__in=items.values("date")).values_list("report_date", "pk"))
    for entry in items:
        entry.daily_id = daily_ids.get(entry.date)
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
    previous = {(u.pk, item.date) for u in item.assignees.all()} if item else set()
    form = MilestoneForm(request.POST if request.method == "POST" else None, instance=item)
    if form.is_valid():
        if item is None:
            form.instance.creator = request.user
        saved = form.save()
        assigned = {(u.pk, saved.date) for u in saved.assignees.all()}
        refresh_assignments(previous | assigned)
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
    previous = {(u.pk, item.date) for u in item.assignees.all()}
    item.delete()
    refresh_assignments(previous)
    messages.success(request, "里程碑已删除。")
    return redirect("milestones")
