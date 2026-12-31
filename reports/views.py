import csv
from collections import defaultdict
from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, connection, transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .auth_forms import EmailBindForm
from .forms import AccountPasswordChangeForm, DailyReportForm, ProfileForm, WeeklyReportForm, build_day_formset
from .assignments import plan_for
from .models import DailyReport, User, WeeklyDayPlan, WeeklyDraft, WeeklyReport
from .workspace import STATUS, merge_draft, published


def current_week_start() -> date:
    today = timezone.localdate()
    return today - timedelta(days=today.weekday())


def parse_date(value: str | None, fallback: date) -> date:
    try:
        return date.fromisoformat(value) if value else fallback
    except ValueError:
        return fallback


def parse_user_id(value: str | None) -> int | None:
    try:
        user_id = int(value) if value else None
    except ValueError:
        return None
    if user_id and User.objects.filter(pk=user_id, is_active=True).exists():
        return user_id
    return None


def active_members():
    return User.objects.filter(is_active=True).order_by("department", "display_name", "username")


@login_required
@never_cache
def dashboard(request):
    today = timezone.localdate()
    week_start = current_week_start()
    hour = timezone.localtime().hour
    if hour < 6:
        greeting = "夜深了"
    elif hour < 11:
        greeting = "早上好"
    elif hour < 14:
        greeting = "中午好"
    elif hour < 18:
        greeting = "下午好"
    else:
        greeting = "晚上好"
    context = {
        "greeting": greeting,
        "today_report": DailyReport.objects.filter(
            user=request.user, report_date=today
        ).first(),
        "weekly_report": WeeklyReport.objects.filter(
            user=request.user, week_start=week_start
        ).first(),
        "recent_daily": request.user.daily_reports.all()[:6],
        "recent_weekly": request.user.weekly_reports.all()[:3],
        "member_count": active_members().count(),
        "today_count": DailyReport.objects.filter(report_date=today).count(),
        "week_count": WeeklyReport.objects.filter(week_start=week_start).count(),
        "recent_activity": DailyReport.objects.select_related("user").filter(
            report_date__gte=today - timedelta(days=7)
        )[:8],
        "week_start": week_start,
        "week_end": week_start + timedelta(days=4),
    }
    return render(request, "reports/dashboard.html", context)


@login_required
@never_cache
def history(request):
    return render(
        request,
        "reports/history.html",
        {
            "daily_reports": request.user.daily_reports.all()[:100],
            "weekly_reports": request.user.weekly_reports.all()[:52],
        },
    )


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def account(request):
    data = request.POST if request.method == "POST" else None
    editing_profile = request.POST.get("action") == "profile"
    profile_form = ProfileForm(data if editing_profile else None, instance=request.user)
    form = AccountPasswordChangeForm(request.user, None if editing_profile else data)
    if profile_form.is_valid():
        profile_form.save()
        messages.success(request, "个人资料已更新。")
        return redirect("account")
    if form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)
        messages.success(request, "密码已更新，当前登录状态已保留。")
        return redirect("account")
    email_form = EmailBindForm(request.user)
    return render(
        request,
        "reports/account.html",
        {"form": form, "email_form": email_form, "profile_form": profile_form},
    )


@login_required
def daily_edit(request, report_id=None):
    report = (
        get_object_or_404(DailyReport, pk=report_id, user=request.user)
        if report_id
        else DailyReport(user=request.user)
    )
    if request.method == "POST":
        form = DailyReportForm(request.POST, instance=report)
        # 自动保存(前端防抖 fetch 带 X-Autosave 头):返回 JSON,不跳转,让作者留在编辑页
        autosave = request.headers.get("X-Autosave") == "1"
        if form.is_valid():
            try:
                with transaction.atomic():
                    form.save()
            except IntegrityError:
                form.add_error("report_date", "这一天已经有日报了，请刷新后修改。")
            else:
                if autosave:
                    return JsonResponse(
                        {
                            "ok": True,
                            "id": report.pk,
                            "editUrl": reverse("daily_edit", args=[report.pk]),
                            "savedAt": timezone.localtime().strftime("%H:%M:%S"),
                        }
                    )
                messages.success(request, "日报已保存。")
                return redirect("dashboard")
        if autosave:
            return JsonResponse(
                {"ok": False, "errors": form.errors.get_json_data()},
                status=400,
            )
    else:
        selected_date = report.report_date if report_id else parse_date(
            request.GET.get("date"), timezone.localdate()
        )
        initial = {"report_date": selected_date}
        week_start = selected_date - timedelta(days=selected_date.weekday())
        draft = WeeklyDraft.objects.filter(
            user=request.user, week_start=week_start
        ).first()
        day_plan = WeeklyDayPlan.objects.filter(
            weekly_report__user=request.user,
            weekly_report__week_start=week_start,
            weekday=selected_date.weekday(),
        ).first()
        if day_plan:
            initial.update(
                {
                    "planned_work": day_plan.planned_work,
                    "expected_result": day_plan.expected_result,
                    "difficulty": day_plan.difficulty,
                    "status": (
                        day_plan.status
                        if day_plan.status in DailyReport.Status.values
                        else DailyReport.Status.NOT_DONE
                    ),
                }
            )
        if draft:
            weekday = selected_date.weekday()
            if f"plan{weekday}" in draft.payload:
                initial["planned_work"] = draft.payload.get(f"plan{weekday}", "")
            if f"goal{weekday}" in draft.payload:
                initial["expected_result"] = draft.payload.get(f"goal{weekday}", "")
            if f"issue{weekday}" in draft.payload:
                initial["difficulty"] = draft.payload.get(f"issue{weekday}", "")
            if f"state{weekday}" in draft.payload:
                status = STATUS[int(draft.payload[f"state{weekday}"])]
                initial["status"] = (
                    status
                    if status in DailyReport.Status.values
                    else DailyReport.Status.NOT_DONE
                )
        next_date = selected_date + timedelta(days=1)
        if next_date.weekday() <= 4:
            next_week = next_date - timedelta(days=next_date.weekday())
            next_day_plan = WeeklyDayPlan.objects.filter(
                weekly_report__user=request.user,
                weekly_report__week_start=next_week,
                weekday=next_date.weekday(),
            ).first()
            if next_day_plan:
                initial["tomorrow_plan"] = next_day_plan.planned_work
        if draft and f"plan{next_date.weekday()}" in draft.payload:
            initial["tomorrow_plan"] = draft.payload[f"plan{next_date.weekday()}"]
        initial["planned_work"] = plan_for(
            request.user.pk, selected_date, initial.get("planned_work", report.planned_work)
        )
        form = DailyReportForm(
            instance=report,
            initial=initial,
        )
    return render(
        request,
        "reports/daily_form.html",
        {"form": form, "report": report if report_id else None},
    )


@login_required
@require_POST
def daily_delete(request, report_id):
    report = get_object_or_404(DailyReport, pk=report_id, user=request.user)
    report.delete()
    messages.success(request, "日报已删除。")
    return redirect("history")


@login_required
def weekly_edit(request, report_id=None):
    report = (
        get_object_or_404(WeeklyReport, pk=report_id, user=request.user)
        if report_id
        else WeeklyReport(user=request.user)
    )
    if request.method == "GET" and request.GET.get("classic") != "1":
        week = report.week_start if report_id else parse_date(request.GET.get("week"), current_week_start())
        if not 1901 <= week.year <= 9998:
            week = current_week_start()
        week -= timedelta(days=week.weekday())
        return render(request, "reports/workspace.html", {"selected_week": week})
    if request.method == "POST":
        original_week = report.week_start if report_id else None
        before = published(report) if report_id else {}
        form = WeeklyReportForm(request.POST, instance=report)
        day_formset = build_day_formset(report, data=request.POST)
        if form.is_valid() and day_formset.is_valid():
            try:
                with transaction.atomic():
                    User.objects.select_for_update().get(pk=request.user.pk)
                    saved_report = form.save()
                    day_formset.instance = saved_report
                    day_formset.save()
                    current = published(saved_report)
                    if original_week and original_week != saved_report.week_start:
                        old_draft = request.user.weekly_drafts.select_for_update().filter(
                            week_start=original_week
                        ).first()
                        merge_draft(old_draft, before, {})
                    draft_before = before if original_week == saved_report.week_start else {}
                    draft = request.user.weekly_drafts.select_for_update().filter(
                        week_start=saved_report.week_start
                    ).first()
                    merge_draft(draft, draft_before, current)
            except IntegrityError:
                form.add_error(None, "保存失败，请检查这一周和每日安排是否重复。")
            else:
                messages.success(request, "周报已保存。")
                return redirect("dashboard")
    else:
        form = WeeklyReportForm(
            instance=report,
            initial=None if report_id else {"week_start": current_week_start()},
        )
        day_formset = build_day_formset(report)
        monday = report.week_start if report_id else current_week_start()
        for index, day_form in enumerate(day_formset.forms):
            day_form.initial["planned_work"] = plan_for(
                request.user.pk, monday + timedelta(days=index), day_form.initial.get("planned_work", "")
            )

    selected_week = current_week_start()
    if form.is_bound:
        selected_week = parse_date(form.data.get("week_start"), selected_week)
    elif report_id:
        selected_week = report.week_start
    related_daily = request.user.daily_reports.filter(
        report_date__range=(selected_week, selected_week + timedelta(days=6))
    ).order_by("report_date")
    return render(
        request,
        "reports/weekly_form.html",
        {
            "form": form,
            "day_formset": day_formset,
            "report": report if report_id else None,
            "related_daily": related_daily,
            "selected_week": selected_week,
            "selected_week_end": selected_week + timedelta(days=4),
        },
    )


@login_required
@require_POST
def weekly_delete(request, report_id):
    with transaction.atomic():
        User.objects.select_for_update().get(pk=request.user.pk)
        report = get_object_or_404(WeeklyReport, pk=report_id, user=request.user)
        request.user.weekly_drafts.filter(week_start=report.week_start).delete()
        report.delete()
    messages.success(request, "周报已删除。")
    return redirect("history")


@login_required
def team_daily(request):
    selected_date = parse_date(request.GET.get("date"), timezone.localdate())
    selected_user_id = parse_user_id(request.GET.get("user"))
    reports = DailyReport.objects.filter(report_date=selected_date).select_related("user")
    if selected_user_id:
        reports = reports.filter(user_id=selected_user_id)
    return render(
        request,
        "reports/team_daily.html",
        {
            "reports": reports,
            "members": active_members(),
            "selected_date": selected_date,
            "selected_user_id": selected_user_id,
            "previous_day": selected_date - timedelta(days=1),
            "next_day": selected_date + timedelta(days=1),
            "is_today": selected_date == timezone.localdate(),
        },
    )


def weekly_team_data(selected_week, selected_user_id=None):
    members = active_members()
    if selected_user_id:
        members = members.filter(pk=selected_user_id)
    week_end = selected_week + timedelta(days=6)
    weekly_reports = (
        WeeklyReport.objects.filter(week_start=selected_week, user__in=members)
        .select_related("user")
        .prefetch_related("day_plans")
    )
    daily_reports = (
        DailyReport.objects.filter(
            report_date__range=(selected_week, week_end), user__in=members
        )
        .select_related("user")
        .order_by("report_date", "user__department", "user__display_name")
    )
    weekly_by_user = {report.user_id: report for report in weekly_reports}
    daily_by_user = defaultdict(list)
    for report in daily_reports:
        daily_by_user[report.user_id].append(report)
    rows = [
        {
            "member": member,
            "weekly": weekly_by_user.get(member.id),
            "dailies": daily_by_user.get(member.id, []),
        }
        for member in members
    ]
    return rows, weekly_reports, daily_reports


def weekly_word_rows(rows, selected_week):
    """Build published Word-export data for every visible team member."""
    export_rows = []
    for row in rows:
        member = row["member"]
        weekly = row["weekly"]
        values = published(weekly) if weekly else {}
        for daily in row["dailies"]:
            weekday = daily.report_date.weekday()
            if weekday <= 4:
                values.setdefault(f"plan{weekday}", daily.planned_work)
                values.setdefault(f"goal{weekday}", daily.expected_result)
                values.setdefault(f"issue{weekday}", daily.difficulty)
                values.setdefault(
                    f"state{weekday}",
                    str(STATUS.index(daily.status))
                    if daily.status in STATUS
                    else "0",
                )
            next_date = daily.report_date + timedelta(days=1)
            if next_date.weekday() <= 4 and daily.tomorrow_plan:
                values.setdefault(
                    f"plan{next_date.weekday()}", daily.tomorrow_plan
                )
        values.setdefault("date", (selected_week + timedelta(days=4)).isoformat())
        values["planDone"] = any(values.get(f"plan{i}") for i in range(5))
        values.setdefault("reviewDone", False)
        export_rows.append(
            {
                "member_id": member.id,
                "start": selected_week.isoformat(),
                "name": member.name,
                "data": values,
            }
        )
    return export_rows


@login_required
def team_weekly(request):
    selected_week = parse_date(request.GET.get("week"), current_week_start())
    selected_week -= timedelta(days=selected_week.weekday())
    selected_user_id = parse_user_id(request.GET.get("user"))
    rows, weekly_reports, daily_reports = weekly_team_data(selected_week, selected_user_id)
    return render(
        request,
        "reports/team_weekly.html",
        {
            "rows": rows,
            "members": active_members(),
            "selected_week": selected_week,
            "selected_week_end": selected_week + timedelta(days=4),
            "previous_week": selected_week - timedelta(days=7),
            "next_week": selected_week + timedelta(days=7),
            "is_current_week": selected_week == current_week_start(),
            "selected_user_id": selected_user_id,
            "word_rows": weekly_word_rows(rows, selected_week),
            "weekly_count": weekly_reports.count(),
            "daily_count": daily_reports.count(),
        },
    )


def csv_safe(value):
    value = str(value or "")
    if value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


def csv_response(filename, header, rows):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow(header)
    writer.writerows(rows)
    return response


@login_required
def export_daily(request):
    selected_date = parse_date(request.GET.get("date"), timezone.localdate())
    selected_user_id = parse_user_id(request.GET.get("user"))
    reports = DailyReport.objects.filter(report_date=selected_date).select_related("user")
    if selected_user_id:
        reports = reports.filter(user_id=selected_user_id)
    rows = [
        [
            report.report_date.isoformat(),
            csv_safe(report.user.name),
            csv_safe(report.user.username),
            csv_safe(report.user.department),
            csv_safe(report.planned_work),
            csv_safe(report.expected_result),
            csv_safe(report.tomorrow_plan),
            csv_safe(report.difficulty),
            report.get_status_display(),
            timezone.localtime(report.updated_at).strftime("%Y-%m-%d %H:%M"),
        ]
        for report in reports
    ]
    return csv_response(
        f"daily-reports-{selected_date}.csv",
        [
            "日期",
            "姓名",
            "账号",
            "部门",
            "今天目标完成",
            "预期成果 / 交付物",
            "下一步工作计划",
            "困难与协助",
            "完成状态",
            "更新时间",
        ],
        rows,
    )


@login_required
def export_weekly(request):
    selected_week = parse_date(request.GET.get("week"), current_week_start())
    selected_week -= timedelta(days=selected_week.weekday())
    selected_user_id = parse_user_id(request.GET.get("user"))
    rows, _, _ = weekly_team_data(selected_week, selected_user_id)
    output = []
    for row in rows:
        member = row["member"]
        weekly = row["weekly"]
        output.append(
            [
                selected_week.isoformat(),
                (selected_week + timedelta(days=4)).isoformat(),
                csv_safe(member.name),
                csv_safe(member.username),
                csv_safe(member.department),
                len(row["dailies"]),
                "已写" if weekly else "未写",
                csv_safe(weekly.week_summary if weekly else ""),
                csv_safe(weekly.unfinished_work if weekly else ""),
                csv_safe(weekly.coordination_needed if weekly else ""),
                csv_safe(weekly.risks if weekly else ""),
                csv_safe(weekly.support_needed if weekly else ""),
                csv_safe(weekly.next_week_plan if weekly else ""),
                csv_safe(weekly.plan_help if weekly else ""),
                weekly.review_date.isoformat() if weekly and weekly.review_date else "",
            ]
        )
    return csv_response(
        f"weekly-reports-{selected_week}.csv",
        [
            "周起始日",
            "周结束日",
            "姓名",
            "账号",
            "部门",
            "日报份数",
            "周报填写状态",
            "本周最重要的工作成果",
            "未完成的工作及原因",
            "本周需要协调的事项",
            "本周遇到的问题 / 风险",
            "需要团队或负责人协助的事项",
            "下周优先推进的工作",
            "协助人、事项与时限",
            "复盘日期",
        ],
        output,
    )


@require_GET
def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:
        return JsonResponse({"status": "unavailable"}, status=503)
    return JsonResponse({"status": "ok"})

