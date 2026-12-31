"""Maintain the reserved milestone lines without submitting reports for employees."""
import re
from datetime import date, timedelta

from django.db.models.signals import pre_save
from django.dispatch import receiver

from .models import DailyReport, Milestone, User, WeeklyDayPlan, WeeklyDraft, WeeklyReport

TAG = re.compile(r"【里程碑 #\d+ · [^】\r\n]*】")


def schedule(deadline, completed_on=None):
    """Three weekdays ending on the deadline, retaining the day of confirmation."""
    if not deadline:
        return []
    days = []
    day = deadline
    while len(days) < 3:
        if day.weekday() < 5:
            days.append(day)
        day -= timedelta(days=1)
    return [d for d in reversed(days) if completed_on is None or d <= completed_on]


def affected(item):
    if not item or not item.date or item.category == Milestone.Category.COMPANY:
        return set()
    return {(uid, day) for uid in item.assignees.values_list("pk", flat=True)
            for day in schedule(item.date)}


def task_lines(user_id, start, end):
    lines = {}
    # A Monday or Tuesday deadline reaches back across a weekend.
    latest = min(end, date.max - timedelta(days=4)) + timedelta(days=4)
    tasks = Milestone.objects.filter(
        assignees=user_id, date__range=(start, latest)
    ).exclude(category=Milestone.Category.COMPANY).order_by("pk")
    for task in tasks:
        title = task.title.replace("】", "］")
        for day in schedule(task.date, task.completed_on):
            if start <= day <= end:
                lines.setdefault(day, []).append(f"【里程碑 #{task.pk} · {title}】")
    return lines


def merge_lines(text, lines):
    if not lines and "【里程碑 #" not in text:
        return text
    personal = TAG.sub("", text.replace("\r\n", "\n")).rstrip("\n")
    return "\n".join(filter(None, [personal, *lines]))


def plan_for(user_id, day, text):
    return merge_lines(text, task_lines(user_id, day, day).get(day, []))


def apply_week(payload, monday, lines):
    for i in range(5):
        key = f"plan{i}"
        day = monday + timedelta(days=i)
        if key in payload or day in lines:
            payload[key] = merge_lines(payload.get(key, ""), lines.get(day, []))


@receiver(pre_save, sender=DailyReport)
def protect_daily(sender, instance, raw=False, **kwargs):
    if not raw:
        day = instance.report_date = date.fromisoformat(str(instance.report_date))
        instance.planned_work = plan_for(instance.user_id, day, instance.planned_work)
        tomorrow = day + timedelta(days=1)
        if "【里程碑 #" in instance.tomorrow_plan:
            instance.tomorrow_plan = plan_for(instance.user_id, tomorrow, instance.tomorrow_plan)


@receiver(pre_save, sender=WeeklyDayPlan)
def protect_plan(sender, instance, raw=False, **kwargs):
    if not raw:
        report = instance.weekly_report
        day = date.fromisoformat(str(report.week_start)) + timedelta(days=int(instance.weekday))
        instance.planned_work = plan_for(report.user_id, day, instance.planned_work)


@receiver(pre_save, sender=WeeklyDraft)
def protect_draft(sender, instance, raw=False, **kwargs):
    if not raw:
        monday = date.fromisoformat(str(instance.week_start))
        apply_week(instance.payload, monday, task_lines(instance.user_id, monday, monday + timedelta(days=4)))


def refresh_assignments(pairs):
    """Called inside the milestone transaction. Avoid cascading daily/weekly signals."""
    from .workspace import published, set_submission_flags

    users = sorted({uid for uid, day in pairs})
    list(User.objects.select_for_update().filter(pk__in=users).order_by("pk"))
    for uid, day in sorted(pairs):
        monday = day - timedelta(days=day.weekday())
        lines = task_lines(uid, day, day).get(day, [])
        for date, field in [(day, "planned_work"), (day - timedelta(days=1), "tomorrow_plan")]:
            rows = DailyReport.objects.select_for_update().filter(user_id=uid, report_date=date)
            row = rows.first()
            if row and (date == day or "【里程碑 #" in row.tomorrow_plan):
                rows.update(**{field: merge_lines(getattr(row, field), lines)})
        report = WeeklyReport.objects.select_for_update().filter(user_id=uid, week_start=monday).first()
        if report:
            plan = report.day_plans.filter(weekday=day.weekday()).first()
            if plan or lines:
                text = merge_lines(plan.planned_work if plan else "", lines)
                if plan:
                    report.day_plans.filter(pk=plan.pk).update(planned_work=text)
                else:
                    WeeklyDayPlan.objects.bulk_create([WeeklyDayPlan(
                        weekly_report=report, weekday=day.weekday(), planned_work=text
                    )])
                report.save(update_fields=["updated_at"])
        draft = WeeklyDraft.objects.select_for_update().filter(user_id=uid, week_start=monday).first()
        if draft:
            key = f"plan{day.weekday()}"
            current = published(report) if report else {}
            draft.payload[key] = merge_lines(draft.payload.get(key, current.get(key, "")), lines)
            set_submission_flags(draft.payload, current)
            draft.save()
