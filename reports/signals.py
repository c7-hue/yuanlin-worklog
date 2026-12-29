from datetime import timedelta

from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import DailyReport, WeeklyDayPlan, WeeklyDraft, WeeklyReport
from .workspace import STATUS, merge_draft, published


@receiver(post_save, sender=DailyReport)
def sync_daily_to_weekly(sender, instance, raw=False, **kwargs):
    """Synchronize daily outcomes without replacing the weekly plan."""
    if raw or instance.report_date.weekday() > 4:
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
            payload[f"actual{weekday}"] = instance.today_work
            payload[f"issue{weekday}"] = instance.blockers
            payload[f"state{weekday}"] = str(STATUS.index(instance.status))
            if instance.expected_result and not payload.get(f"goal{weekday}"):
                payload[f"goal{weekday}"] = instance.expected_result
            payload["date"] = payload.get("date") or (
                week_start + timedelta(days=4)
            ).isoformat()
            payload["name"] = instance.user.name
            payload.setdefault("planDone", False)
            payload["reviewDone"] = False
            draft.payload = payload
            draft.save()
        return

    before = published(report)
    day, _ = WeeklyDayPlan.objects.get_or_create(
        weekly_report=report, weekday=weekday
    )
    day.actual_completion = instance.today_work
    day.difficulty = instance.blockers
    day.status = instance.status
    if instance.expected_result and not day.expected_result:
        day.expected_result = instance.expected_result
    day.save()
    report.save(update_fields=["updated_at"])
    if draft:
        merge_draft(draft, before, published(report))

