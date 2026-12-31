"""An employee's weekly workspace: every autosave is published to the team."""
import json
from datetime import date, timedelta

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .assignments import apply_week, task_lines
from .models import DailyReport, User, WeeklyDayPlan, WeeklyDraft, WeeklyReport


class WorkspaceError(ValueError):
    pass


STATUS = ["unmarked", "completed", "partial", "not_done", "adjusted"]
PLAN = {"coord": "coordination_needed", "help": "plan_help"}
REVIEW = dict(enumerate(("week_summary", "unfinished_work", "risks", "support_needed",
                         "next_week_plan")))
REVIEW = {f"review{i}": value for i, value in REVIEW.items()}
DAY = {"plan": "planned_work", "goal": "expected_result", "issue": "difficulty",
       "actual": "actual_completion"}
TEXT = set(PLAN) | set(REVIEW) | {f"{key}{i}" for key in DAY for i in range(5)}
PLAN_SECTION = list(PLAN) + [f"{key}{i}" for key in ("plan", "goal", "issue") for i in range(5)]
REVIEW_SECTION = (
    list(REVIEW)
    + ["date"]
    + [f"actual{i}" for i in range(5)]
    + [f"state{i}" for i in range(5)]
)
DRAFT_VALUES = TEXT | {"date"} | {f"state{i}" for i in range(5)}


def published(report):
    data = {key: getattr(report, field) for key, field in (PLAN | REVIEW).items()}
    data["date"] = (report.review_date or report.week_end).isoformat()
    data["reviewDone"] = bool(report.review_date or any(data[key] for key in REVIEW))
    data["planDone"] = False
    for day in report.day_plans.all():
        for key, field in DAY.items():
            data[f"{key}{day.weekday}"] = getattr(day, field)
        data["planDone"] |= bool(day.planned_work)
        data[f"state{day.weekday}"] = str(STATUS.index(day.status) if day.status in STATUS else 0)
    return data


def version(report, draft):
    return "|".join(obj.updated_at.isoformat() if obj else "" for obj in (report, draft))


def set_submission_flags(data, current):
    """A section counts as shared when the published values match the content."""
    for part, keys in (("plan", PLAN_SECTION), ("review", REVIEW_SECTION)):
        data[part + "Done"] = bool(
            current.get(part + "Done")
            and all(data.get(key, "") == current.get(key, "") for key in keys)
        )


def merge_draft(draft, before, current):
    """Refresh published values without overwriting private draft changes."""
    if not draft:
        return
    payload = dict(draft.payload)
    for key in DRAFT_VALUES:
        if payload.get(key, "") == before.get(key, ""):
            payload[key] = current.get(key, "")

    if not any(payload.get(key, "") != current.get(key, "") for key in DRAFT_VALUES):
        draft.delete()
        return

    set_submission_flags(payload, current)
    draft.payload = payload
    draft.save()


def clean(raw, monday, action):
    if not isinstance(raw, dict) or action not in ("draft", "plan", "review"):
        raise WorkspaceError("请求格式错误")
    data = {}
    for key in TEXT:
        val = raw.get(key, "")
        if not isinstance(val, str) or len(val) > 5000 or "\0" in val:
            raise WorkspaceError("每项最多填写 5000 字")
        data[key] = val
    for i in range(5):
        key = f"state{i}"
        if raw.get(key, "0") not in ("0", "1", "2", "3", "4"):
            raise WorkspaceError("无效的完成状态")
        data[key] = raw.get(key, "0")
    data["date"] = date.fromisoformat(raw.get("date") or (monday + timedelta(days=4)).isoformat()).isoformat()
    today = timezone.localdate()
    if action == "review" and monday > today:
        raise WorkspaceError("未来工作周暂不能填写复盘")
    if action != "draft" and not any(data[f"{action}{i}"].strip() for i in range(5)):
        raise WorkspaceError("请先填写工作内容")
    return data


def submit(report, data, action):
    fields = PLAN if action == "plan" else REVIEW
    for key, field in fields.items():
        setattr(report, field, data[key])
    if action == "review":
        report.review_date = date.fromisoformat(data["date"])
    report.save()
    existing = {row.weekday: row for row in report.day_plans.all()}
    for i in range(5):
        row = existing.get(i) or WeeklyDayPlan(weekly_report=report, weekday=i)
        for key, field in DAY.items():
            if (key == "actual") == (action == "review"):
                setattr(row, field, data[f"{key}{i}"])
        index = int(data[f"state{i}"])
        if index or row.status != "not_started":
            row.status = STATUS[index]
        row.save()


def sync_draft_to_daily(user, monday, data):
    """Keep existing daily records aligned with the latest private weekly draft."""
    from .signals import sync_guard

    with sync_guard():
        for weekday in range(5):
            report_date = monday + timedelta(days=weekday)
            daily = DailyReport.objects.filter(
                user=user, report_date=report_date
            ).first()
            if daily:
                daily.planned_work = data.get(
                    f"plan{weekday}", daily.planned_work
                )
                daily.expected_result = data.get(
                    f"goal{weekday}", daily.expected_result
                )
                daily.difficulty = data.get(
                    f"issue{weekday}", daily.difficulty
                )
                if f"state{weekday}" in data:
                    status = STATUS[int(data[f"state{weekday}"])]
                    daily.status = (
                        status
                        if status in DailyReport.Status.values
                        else DailyReport.Status.NOT_DONE
                    )
                daily.save()

            previous_daily = DailyReport.objects.filter(
                user=user, report_date=report_date - timedelta(days=1)
            ).first()
            plan_key = f"plan{weekday}"
            if previous_daily and plan_key in data:
                previous_daily.tomorrow_plan = data[plan_key]
                previous_daily.save()


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def workspace(request):
    user = request.user
    if request.method == "GET":
        reports = {r.week_start: r for r in user.weekly_reports.prefetch_related("day_plans")}
        drafts = {d.week_start: d for d in user.weekly_drafts.all()}
        daily_reports = list(user.daily_reports.all())
        daily = {str(item.report_date): {
            "planned_work": item.planned_work, "expected_result": item.expected_result, "tomorrow_plan": item.tomorrow_plan,
            "difficulty": item.difficulty,
            "status": item.get_status_display()
        } for item in daily_reports}
        daily_by_week = {}
        next_plan_by_week = {}
        for item in daily_reports:
            if item.report_date.weekday() > 4:
                continue
            monday = item.report_date - timedelta(days=item.report_date.weekday())
            daily_by_week.setdefault(monday, []).append(item)
            next_date = item.report_date + timedelta(days=1)
            if next_date.weekday() <= 4 and item.tomorrow_plan.strip():
                next_monday = next_date - timedelta(days=next_date.weekday())
                next_plan_by_week.setdefault(next_monday, []).append(
                    (next_date.weekday(), item.tomorrow_plan)
                )
        assignments = task_lines(user.pk, date.min, date.max)
        weeks = {day - timedelta(days=day.weekday()) for day in assignments}
        records, versions = {}, {}
        for week in weeks | reports.keys() | drafts.keys() | daily_by_week.keys() | next_plan_by_week.keys():
            r, d = reports.get(week), drafts.get(week)
            key = week.isoformat()
            current = published(r) if r else {}
            values = current.copy()
            if d:
                values = {**values, **d.payload}
            else:
                for item in daily_by_week.get(week, []):
                    weekday = item.report_date.weekday()
                    values[f"plan{weekday}"] = item.planned_work
                    values[f"goal{weekday}"] = item.expected_result
                    values[f"issue{weekday}"] = item.difficulty
                    values[f"state{weekday}"] = str(
                        STATUS.index(item.status) if item.status in STATUS else 0
                    )
                for weekday, plan in next_plan_by_week.get(week, []):
                    values[f"plan{weekday}"] = plan
            apply_week(values, week, assignments)
            values.setdefault("date", (week + timedelta(days=4)).isoformat())
            set_submission_flags(values, current)
            records[key] = {**values, "name": user.name}
            versions[key] = version(r, d)
        return JsonResponse({"name": user.name, "records": records,
                             "versions": versions, "daily": daily})

    try:
        body = json.loads(request.body)
        week = date.fromisoformat(body["week"])
        if week.weekday() or not 1900 <= week.year <= 9998:
            raise WorkspaceError("请选择工作周的周一")
        action = body["action"]
        data = clean(body["data"], week, action)
    except WorkspaceError as err:
        return JsonResponse({"message": str(err)}, status=400)
    except (KeyError, TypeError, OverflowError, ValueError):
        return JsonResponse({"message": "请检查日期和表格内容"}, status=400)

    with transaction.atomic():
        User.objects.select_for_update().get(pk=user.pk)
        report = WeeklyReport.objects.select_for_update().filter(user=user, week_start=week).first()
        draft = WeeklyDraft.objects.select_for_update().filter(user=user, week_start=week).first()
        if body.get("version", "|") != version(report, draft):
            return JsonResponse({"message": "另一窗口已更新，请导出当前内容后刷新。"}, status=409)
        before = published(report) if report else {}
        # developer-mm: sync milestone task lines into the weekly data before publish.
        apply_week(data, week, task_lines(user.pk, week, week + timedelta(days=4)))
        report = report or WeeklyReport(user=user, week_start=week)
        if action != "draft":
            # Legacy explicit publish, kept for older clients; autosave publishes too.
            submit(report, data, action)
        else:
            # Autosave publishes immediately: saved content is visible to the team.
            submit(report, data, "plan")
            if week <= timezone.localdate():
                submit(report, data, "review")
                if not any(data[f"review{i}"].strip() for i in range(5)):
                    report.review_date = None
                    report.save(update_fields=["review_date"])
        current = published(report)
        set_submission_flags(data, current)
        draft, _ = WeeklyDraft.objects.update_or_create(
            user=user, week_start=week, defaults={"payload": data}
        )
        if action == "draft":
            # Drop the private copy once everything is shared; keep only values
            # that stay private (e.g. review notes for a future week).
            merge_draft(draft, before, current)
            draft = WeeklyDraft.objects.filter(user=user, week_start=week).first()
            sync_draft_to_daily(user, week, data)
    return JsonResponse({"version": version(report, draft), "planDone": data["planDone"],
                         "reviewDone": data["reviewDone"]})
