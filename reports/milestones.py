import secrets
import time

from django import forms
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.contrib import messages
from django.contrib.auth.models import Group
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from .center import role
from .assignments import affected, refresh_assignments, schedule
from .task_import import ImportProblem, extract, preview, save_tasks
from .task_reader import SUFFIXES
from .models import Milestone, User

Category = Milestone.Category


def management(user):
    return role(user) in ("owner", "manager")


class Members(forms.ModelMultipleChoiceField):
    def label_from_instance(self, user):
        return f"{user.job_title or '成员'} · {user.name}（{user.username}）"


# Reuse V5's administrator-assigned CTO account, never the editable profile title.
CTO_GROUP = "里程碑 CTO 代导入"
SECTIONS = {Category.SOFTWARE: "里程碑负责板块·软件", Category.HARDWARE: "里程碑负责板块·硬件"}


def creation_sections(user):
    if role(user) == "owner":
        return Category.values
    groups = set(user.groups.values_list("name", flat=True))
    return [key for key, name in SECTIONS.items() if CTO_GROUP in groups or name in groups]


class SectionForm(forms.Form):
    member = forms.ModelChoiceField(label="成员", queryset=User.objects.filter(is_active=True)
                                    .exclude(is_superuser=True, is_staff=True).order_by("username"))
    section = forms.ChoiceField(label="负责板块", choices=[
        ("", "请选择"), ("software", "软件"), ("hardware", "硬件"),
        ("both", "软件和硬件"),
    ])

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["member"].label_from_instance = lambda u: f"{u.name}（{u.username}）"

    def save(self):
        member = User.objects.select_for_update().get(pk=self.cleaned_data["member"].pk)
        for key, name in SECTIONS.items():
            group, _ = Group.objects.get_or_create(name=name)
            if self.cleaned_data["section"] in (key, "both"):
                member.groups.add(group)
            else:
                member.groups.remove(group)


def section_settings(request):
    form = SectionForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and request.POST.get("action") == "revoke":
        target = request.POST.get("member", "")
        scope = request.POST.get("scope")
        if not target.isdecimal() or len(target) > 18 or scope not in ("cto", "sections"):
            raise PermissionDenied
        member = get_object_or_404(form.fields["member"].queryset.select_for_update(), pk=int(target))
        names = [CTO_GROUP] if scope == "cto" else list(SECTIONS.values())
        groups = list(member.groups.filter(name__in=names))
        current = ",".join(sorted(str(g.pk) for g in groups))
        if not current or current != request.POST.get("grant"):
            messages.warning(request, "授权已变更，请重新核对当前分配。")
        else:
            member.groups.remove(*groups)
            label = "CTO" if scope == "cto" else "板块"
            messages.success(request, f"已取消 {member.name} 的{label}授权，已有任务已保留。")
        return redirect(reverse("milestone_create") + "?sections=1#assignments")
    if form.is_valid():
        form.save()
        messages.success(request, "已更新成员负责板块。")
        return redirect(reverse("milestone_create") + "?sections=1")
    rows = []
    for member in form.fields["member"].queryset.prefetch_related("groups"):
        groups = {g.name: str(g.pk) for g in member.groups.all()}
        areas = "、".join(key.label for key, name in SECTIONS.items() if name in groups)
        grants = []
        if CTO_GROUP in groups:
            grants.append(("cto", "CTO · 软件和硬件", groups[CTO_GROUP]))
        if areas:
            ids = ",".join(sorted(groups[name] for name in SECTIONS.values() if name in groups))
            grants.append(("sections", areas, ids))
        rows.append((member, grants))
    return render(request, "reports/milestones.html", {"section_form": form, "rows": rows})


class MilestoneForm(forms.ModelForm):
    def restrict_creation(self, user, sections):
        category = self.fields["category"]
        category.choices = [(k, v) for k, v in Category.choices if k in sections]
        category.required = True
        category.help_text = ""
        self.fields["status"].choices = [(k, v) for k, v in Milestone.Status.choices if k != Milestone.Status.DONE]
        field = self.fields["assignees"]
        if user.groups.filter(name=CTO_GROUP).exists():
            self.cto_id = user.pk
            field.required = True
            field.queryset = field.queryset.filter(Q(pk=user.pk) | Q(groups__name__in=list(SECTIONS.values()))).distinct().prefetch_related("groups")
            field.help_text = "选择自己或对应板块成员，可多选。缺少成员时请主管理员在「负责板块」中分配。"
            def label(u):
                names = {g.name for g in u.groups.all()}
                areas = "、".join(k.label for k, n in SECTIONS.items() if n in names)
                return f"{'本人' if u.pk == user.pk else areas} · {u.name}（{u.username}）"
            field.label_from_instance = label
        else:
            self.self_id = user.pk
            field.queryset = field.queryset.filter(pk=user.pk)
            field.label = "负责人"
            field.help_text = "自动指定为你本人。"
            field.disabled = True
            self.initial["assignees"] = [user.pk]

    assignees = Members(
        queryset=User.objects.filter(is_active=True).order_by("job_title", "username"),
        required=False, widget=forms.CheckboxSelectMultiple, label="负责人（可多选）",
        help_text="含截止日共三个工作日，自动跳过周末。任一负责人确认完成，全员停止后续安排。留空仅展示在时间线。",
    )

    category = forms.ChoiceField(choices=Category.choices, label="类别", required=False, help_text="公司发展仅管理人员可见，不写入共享汇报。")

    def clean_category(self):
        return self.cleaned_data["category"] or self.instance.category or Category.SOFTWARE

    def clean_title(self):
        return " ".join(self.cleaned_data["title"].splitlines())

    def clean(self):
        data = super().clean()
        if hasattr(self, "self_id") and any(
            value != str(self.self_id) for value in self.data.getlist("assignees")
        ):
            self.add_error("assignees", "仅可为本人创建里程碑。")
        if hasattr(self, "cto_id") and data.get("category") in SECTIONS:
            group = SECTIONS[data["category"]]
            if any(u.pk != self.cto_id and group not in {g.name for g in u.groups.all()}
                   for u in data.get("assignees") or []):
                self.add_error("assignees", "请选择与当前板块匹配的负责人。")
        day = data.get("date")
        if day and not 1901 <= day.year <= 9998:
            self.add_error("date", "请选择有效的计划日期。")
        if not day:
            data["status"] = Milestone.Status.PLANNED
        if data.get("category") == Category.COMPANY:
            if any(not management(u) for u in data.get("assignees") or []):
                self.add_error("assignees", "公司发展仅可指派给主管理员或汇报管理员。")
        return data

    class Meta:
        model = Milestone
        fields = ("category", "title", "status", "date", "assignees", "details")
        help_texts = {
            "date": "留空存入待添加任务。周末截止时，安排在此前三个工作日。",
        }
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "例如，首版手环样机完成测试"}),
            "date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "details": forms.Textarea(attrs={"rows": 5, "placeholder": "记录验收标准、关键进展或实际成果（选填）"}),
        }


@never_cache
@login_required
@require_safe
def timeline(request):
    status = request.GET.get("status", "")
    items = Milestone.objects.select_related("creator", "completed_by").prefetch_related("assignees")
    category = request.GET.get("category", "")
    if category not in Category.values:
        category = ""
    can_view_company = management(request.user)
    if not can_view_company:
        if category == Category.COMPANY:
            raise PermissionDenied
        items = items.exclude(category=Category.COMPANY)
    if category:
        items = items.filter(category=category)
    pending = request.GET.get("pending") == "1"
    pending_count = items.filter(date__isnull=True).count()
    items = items.filter(date__isnull=pending)
    if pending:
        items = items.order_by("pk")
    else:
        items = items.order_by("date", "pk")
    if not pending and status in Milestone.Status.values:
        items = items.filter(status=status)
    else:
        status = ""
    sections = creation_sections(request.user)
    today = timezone.localdate()
    for entry in items:
        entry.days = schedule(entry.date, entry.completed_on) if entry.assignees.all() and entry.category != Category.COMPANY else []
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
        "can_create": bool(sections), "create_category": category if category in sections else next(iter(sections), ""),
        "can_manage": role(request.user) == "owner", "can_view_company": can_view_company,
        "import_category": category if category and (category != Category.COMPANY or role(request.user) == "owner") else Category.SOFTWARE,
        "category": category, "pending": pending, "pending_count": pending_count,
        "categories": [(k, v) for k, v in Category.choices if can_view_company or k != Category.COMPANY],
    })


@login_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def edit(request, pk=None):
    owner = role(request.user) == "owner"
    if request.GET.get("sections") == "1":
        if not owner or pk is not None:
            raise PermissionDenied
        return section_settings(request)
    sections = creation_sections(request.user)
    if not sections or (pk is not None and not owner):
        raise PermissionDenied
    item = get_object_or_404(Milestone.objects.select_for_update(), pk=pk) if pk is not None else None
    previous = affected(item) if request.method == "POST" else set()
    initial = {} if item else {"category": sections[0]}
    if not item and request.GET.get("category") in sections:
        initial["category"] = request.GET["category"]
    form = MilestoneForm(request.POST if request.method == "POST" else None, instance=item, initial=initial)
    if not owner:
        form.restrict_creation(request.user, sections)
    if form.is_valid():
        if item is None:
            form.instance.creator = request.user
        if form.instance.status != Milestone.Status.DONE:
            form.instance.completed_on = None
            form.instance.completed_by = None
        saved = form.save()
        refresh_assignments(previous | affected(saved))
        messages.success(request, "里程碑已保存。" if saved.date else "已存入待添加任务，设置截止日期后进入排期。")
        return redirect(reverse("milestones") + ("" if saved.date else "?pending=1"))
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


@never_cache
@login_required
@require_POST
@transaction.atomic
def complete(request, pk):
    item = get_object_or_404(Milestone.objects.select_for_update(), pk=pk)
    if not item.date or (item.category == Category.COMPANY and not management(request.user)):
        raise PermissionDenied
    undo = request.POST.get("action") == "undo"
    members = list(item.assignees.order_by("pk"))
    if undo:
        if request.user.pk != item.completed_by_id and role(request.user) != "owner":
            raise PermissionDenied
    elif request.user not in members:
        raise PermissionDenied
    if undo != (item.status == Milestone.Status.DONE) or (undo and not item.completed_on):
        messages.info(request, "任务状态已更新，请重新查看。")
        return redirect("milestones")

    today = timezone.localdate()
    state = [pk, request.user.pk, undo, item.title, item.category, item.status,
             str(item.date), str(today), str(item.completed_on), item.completed_by_id,
             [member.pk for member in members]]
    key = "milestone_confirmation"
    if "token" not in request.POST:
        token = secrets.token_urlsafe(24)
        request.session[key] = {"token": token, "state": state, "expires": time.time() + 600}
        return render(request, "reports/milestones.html", {
            "confirm_item": item, "members": members, "undo": undo, "token": token,
        })
    challenge = request.session.pop(key, {})
    if (request.POST.get("ack") != "yes" or challenge.get("state") != state
            or challenge.get("expires", 0) < time.time()
            or request.POST["token"] != challenge.get("token")):
        messages.warning(request, "本次操作未生效，请重新核对任务后再确认。")
        return redirect("milestones")

    cutoff = item.completed_on if undo else today
    item.completed_on = None if undo else today
    item.completed_by = None if undo else request.user
    item.status = Milestone.Status.ACTIVE if undo else Milestone.Status.DONE
    item.save(update_fields=["status", "completed_on", "completed_by"])
    refresh_assignments({(uid, day) for uid, day in affected(item) if day > cutoff})
    messages.success(request, "已撤销完成，任务恢复为进行中。" if undo else "已完成任务。如有误，可在已达成中撤销。")
    return redirect("milestones")


class CTOForm(forms.Form):
    account = forms.ModelChoiceField(
        label="CTO 账号", required=True, empty_label="请选择 CTO 账号",
        queryset=User.objects.filter(is_active=True).exclude(is_superuser=True, is_staff=True),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields["account"]
        field.label_from_instance = lambda u: f"{u.name}（{u.username}）"
        field.initial = field.queryset.filter(groups__name=CTO_GROUP).first()


class ImportForm(forms.Form):
    file = forms.FileField(label="任务文件", widget=forms.FileInput(
        attrs={"accept": ",".join("." + ext for ext in SUFFIXES)}))
    year = forms.IntegerField(label="起始年份", min_value=1901, max_value=9997,
                              help_text="仅用于未写年份的日期。12 月后接 1 月时自动跨年。")
    engineer = forms.ModelChoiceField(label="默认负责人", queryset=User.objects.filter(is_active=True),
                                      required=False, empty_label="在预览中选择")

    def __init__(self, *args, category, user, may_assign, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["year"].initial = timezone.localdate().year
        field = self.fields["engineer"]
        field.help_text = "优先匹配文件中的负责人，未填写时使用此账号。"
        field.label_from_instance = lambda u: f"{u.job_title or '成员'} · {u.name}（{u.username}）"
        if category == Category.COMPANY:
            field.queryset = field.queryset.filter(
                Q(is_superuser=True, is_staff=True) | Q(groups__name="汇报管理员")
            ).distinct()
            field.initial = user
        elif not may_assign:
            field.help_text = "导入的任务只会分配给你。"
            field.queryset = field.queryset.filter(pk=user.pk)
            field.initial = user
        else:
            title = "硬件工程师" if category == Category.HARDWARE else "软件工程师"
            engineers = field.queryset.filter(job_title=title)
            if engineers.count() == 1:
                field.initial = engineers.first()


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def import_software(request):
    owner = role(request.user) == "owner"
    category = (request.POST if request.method == "POST" else request.GET).get("category", Category.SOFTWARE)
    if category not in Category.values or (category == Category.COMPANY and not owner):
        raise PermissionDenied
    choices = [(key, value) for key, value in Category.choices if key != Category.COMPANY or owner]
    args = (request.POST, request.FILES) if request.method == "POST" else ()
    # A profile job title is editable by the employee and cannot grant privileges.
    assigning = request.method == "POST" and request.POST.get("action") == "set_cto"
    if assigning and not owner:
        raise PermissionDenied
    cto_form = CTOForm(request.POST if assigning else None) if owner else None
    if assigning:
        if "account" not in request.POST:
            raise PermissionDenied
        if cto_form.is_valid():
            group, _ = Group.objects.get_or_create(name=CTO_GROUP)
            group = Group.objects.select_for_update().get(pk=group.pk)
            account = cto_form.cleaned_data["account"]
            group.user_set.set([account])
            messages.success(request, f"已授权 {account.username} 代为导入软件和硬件任务。")
            return redirect(reverse("milestone_import") + "?category=" + category)
        args = ()
    may_assign = owner or request.user.groups.filter(name=CTO_GROUP).exists()
    form = ImportForm(*args, category=category, user=request.user, may_assign=may_assign)
    allowed = form.fields["engineer"].queryset
    context = {"category": category, "category_label": Category(category).label}
    if request.method == "POST" and request.POST.get("action") == "confirm":
        try:
            scheduled, pending, skipped = save_tasks(request, category, allowed)
        except ImportProblem as error:
            messages.error(request, str(error))
            return redirect(reverse("milestone_import") + "?category=" + category)
        messages.success(request, f"新增 {scheduled} 个{Category(category).label}里程碑、{pending} 项待添加任务，跳过 {skipped} 项重复任务。")
        return redirect(reverse("milestones") + "?category=" + category + ("&pending=1" if pending and not scheduled else ""))
    if form.is_valid():
        try:
            rows = extract(form.cleaned_data["file"], form.cleaned_data["year"])
        except ImportProblem as error:
            form.add_error("file", str(error))
        else:
            default = form.cleaned_data["engineer"] if may_assign else request.user
            cto_ids = set(allowed.filter(groups__name=CTO_GROUP).values_list("pk", flat=True))
            data = preview(rows, request.user, category, list(allowed.order_by("username")), default, cto_ids)
            return render(request, "reports/milestones.html", {
                **context, **data, "filename": form.cleaned_data["file"].name,
            })
    return render(request, "reports/milestones.html", {
        **context, "form": form, "importing": True, "import_choices": choices, "cto_form": cto_form,
    })
