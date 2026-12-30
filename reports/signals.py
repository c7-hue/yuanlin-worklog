from contextvars import ContextVar
from contextlib import contextmanager
from datetime import timedelta

from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import DailyReport, WeeklyDayPlan, WeeklyDraft, WeeklyReport
from .workspace import STATUS, merge_draft, published, set_submission_flags

SYNCING = ContextVar("daily_weekly_sync", default=False)


@contextmanager
def sync_guard():
    token = SYNCING.set(True)
    try:
        yield
    finally:
        SYNCING.reset(token)


def update_draft_values(draft, values, current):
    """Apply fields explicitly edited in a daily report to its private draft."""
    if not draft or not draft.pk:
        return
    payload = dict(draft.payload)
    payload.update(values)
    set_submission_flags(payload, current)
    draft.payload = payload
    draft.save()


def sync_adjacent_daily_reports(instance):
    """Keep the neighbouring daily records aligned with the same cross-day plan."""
    next_date = instance.report_date + timedelta(days=1)
    previous_date = instance.report_date - timedelta(days=1)
    with sync_guard():
        if next_date.weekday() <= 4:
            next_daily = DailyReport.objects.filter(
                user=instance.user, report_date=next_date
            ).first()
            if next_daily:
                next_daily.planned_work = instance.tomorrow_plan
                next_daily.save()

        previous_daily = DailyReport.objects.filter(
            user=instance.user, report_date=previous_date
        ).first()
        if previous_daily:
            previous_daily.tomorrow_plan = instance.planned_work
            previous_daily.save()


def sync_next_day_plan(instance):
    next_date = instance.report_date + timedelta(days=1)
    if next_date.weekday() > 4:
        return
    next_week = next_date - timedelta(days=next_date.weekday())
    next_report = WeeklyReport.objects.filter(
        user=instance.user, week_start=next_week
    ).first()
    next_draft = WeeklyDraft.objects.filter(
        user=instance.user, week_start=next_week
    ).first()
    if next_report:
        before = published(next_report)
        with sync_guard():
            day, _ = WeeklyDayPlan.objects.get_or_create(
                weekly_report=next_report, weekday=next_date.weekday()
            )
            day.planned_work = instance.tomorrow_plan
            day.save()
        next_report.save(update_fields=["updated_at"])
        if next_draft:
            current = published(next_report)
            merge_draft(next_draft, before, current)
            update_draft_values(
                next_draft,
                {f"plan{next_date.weekday()}": instance.tomorrow_plan},
                current,
            )
    elif next_draft:
        payload = dict(next_draft.payload)
        payload[f"plan{next_date.weekday()}"] = instance.tomorrow_plan
        payload["planDone"] = False
        next_draft.payload = payload
        next_draft.save()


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

    sync_adjacent_daily_reports(instance)
    if not report:
        if draft:
            payload = dict(draft.payload)
            payload[f"plan{weekday}"] = instance.planned_work
            payload[f"goal{weekday}"] = instance.expected_result
            payload[f"issue{weekday}"] = instance.difficulty
            payload[f"state{weekday}"] = str(STATUS.index(instance.status))
            payload["date"] = payload.get("date") or (
                week_start + timedelta(days=4)
            ).isoformat()
            payload["name"] = instance.user.name
            payload["planDone"] = False
            payload["reviewDone"] = False
            draft.payload = payload
            draft.save()
        sync_next_day_plan(instance)
        return

    before = published(report)
    with sync_guard():
        day, _ = WeeklyDayPlan.objects.get_or_create(
            weekly_report=report, weekday=weekday
        )
        day.planned_work = instance.planned_work
        day.expected_result = instance.expected_result
        day.difficulty = instance.difficulty
        day.status = instance.status
        day.save()
    report.save(update_fields=["updated_at"])
    if draft:
        current = published(report)
        merge_draft(draft, before, current)
        update_draft_values(
            draft,
            {
                f"plan{weekday}": instance.planned_work,
                f"goal{weekday}": instance.expected_result,
                f"issue{weekday}": instance.difficulty,
                f"state{weekday}": str(STATUS.index(instance.status)),
            },
            current,
        )
    sync_next_day_plan(instance)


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
    with sync_guard():
        if daily:
            daily.planned_work = instance.planned_work
            daily.expected_result = instance.expected_result
            daily.difficulty = instance.difficulty
            daily.status = (
                instance.status
                if instance.status in DailyReport.Status.values
                else DailyReport.Status.NOT_DONE
            )
            daily.save()

        previous_daily = DailyReport.objects.filter(
            user=weekly.user, report_date=report_date - timedelta(days=1)
        ).first()
        if previous_daily:
            previous_daily.tomorrow_plan = instance.planned_work
            previous_daily.save()

