from contextvars import ContextVar
from contextlib import contextmanager
from datetime import timedelta

from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import DailyReport, WeeklyDayPlan, WeeklyDraft, WeeklyReport
from .workspace import STATUS, merge_draft, published

SYNCING = ContextVar("daily_weekly_sync", default=False)


@contextmanager
def sync_guard():
    token = SYNCING.set(True)
    try:
        yield
    finally:
        SYNCING.reset(token)


@receiver(post_save, sender=DailyReport)
def sync_daily_to_weekly(sender, instance, raw=False, **kwargs):
    """Synchronize daily outcomes without replacing the weekly plan."""
    if raw or SYNCING.get() or instance.report_date.weekday() > 4:
        return
    week_start = instance.report_date - timedelta(days=instance.report_date.weekday())
    weekday = instance.report_date.weekday()
    report = WeeklyReport.objects.filter(
        user=instance.user, week_start=week_start
    ).first()
    draft = WeeklyDraft.objects.filter(
        user=instance.user, week_start=week_start
    ).first()

    if not report:
        if draft:
            payload = dict(draft.payload)
            payload[f"plan{weekday}"] = instance.today_work
            payload[f"goal{weekday}"] = instance.expected_result
            payload[f"issue{weekday}"] = instance.blockers
            payload[f"state{weekday}"] = str(STATUS.index(instance.status))
            payload["date"] = payload.get("date") or (
                week_start + timedelta(days=4)
            ).isoformat()
            payload["name"] = instance.user.name
            payload["planDone"] = any(payload.get(f"plan{i}") for i in range(5))
            payload["reviewDone"] = False
            draft.payload = payload
            draft.save()
        return

    before = published(report)
    with sync_guard():
        day, _ = WeeklyDayPlan.objects.get_or_create(
            weekly_report=report, weekday=weekday
        )
        day.planned_work = instance.today_work
        day.expected_result = instance.expected_result
        day.difficulty = instance.blockers
        day.status = instance.status
        day.save()
    report.save(update_fields=["updated_at"])
    if draft:
        merge_draft(draft, before, published(report))


@receiver(post_save, sender=WeeklyDayPlan)
def sync_weekly_to_daily(sender, instance, raw=False, **kwargs):
    """Keep an existing daily report aligned when its weekly plan is edited."""
    if raw or SYNCING.get():
        return
    weekly = instance.weekly_report
    report_date = weekly.week_start + timedelta(days=instance.weekday)
    daily = DailyReport.objects.filter(
        user=weekly.user, report_date=report_date
    ).first()
    if not daily:
        return
    with sync_guard():
        daily.today_work = instance.planned_work
        daily.expected_result = instance.expected_result
        daily.blockers = instance.difficulty
        daily.status = (
            instance.status
            if instance.status in DailyReport.Status.values
            else DailyReport.Status.NOT_DONE
        )
        daily.save()

