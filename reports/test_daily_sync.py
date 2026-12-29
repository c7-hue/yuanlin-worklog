from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import DailyReport, User, WeeklyDraft, WeeklyReport
from .workspace import published


class DailySyncTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("daily-sync")
        cls.day = timezone.localdate()
        cls.week = cls.day - timedelta(days=cls.day.weekday())

    def setUp(self):
        self.client.force_login(self.user)
        self.report = WeeklyReport.objects.create(
            user=self.user, week_start=self.week, week_summary="公开复盘"
        )
        for weekday in range(5):
            self.report.day_plans.create(
                weekday=weekday,
                planned_work=f"原计划{weekday}",
                expected_result="",
                status="not_started",
            )

    def test_daily_save_syncs_matching_weekly_fields(self):
        daily = DailyReport.objects.create(
            user=self.user,
            report_date=self.day,
            planned_work="今天完成的实际成果",
            expected_result="交付文档",
            tomorrow_plan="明天继续",
            difficulty="需要接口支持",
            status="partial",
        )
        weekday = self.day.weekday()
        day = self.report.day_plans.get(weekday=weekday)
        self.assertEqual(day.planned_work, "今天完成的实际成果")
        self.assertEqual(day.expected_result, "交付文档")
        self.assertEqual(day.difficulty, "需要接口支持")
        self.assertEqual(day.status, "partial")
        self.assertEqual(day.actual_completion, "")

        daily.planned_work = "修改后的实际成果"
        daily.status = "completed"
        daily.save()
        day.refresh_from_db()
        self.assertEqual(day.planned_work, "修改后的实际成果")
        self.assertEqual(day.status, "completed")

    def test_daily_sync_preserves_private_draft_changes(self):
        draft = WeeklyDraft.objects.create(
            user=self.user,
            week_start=self.week,
            payload={**published(self.report), "review2": "私人未发布风险"},
        )
        DailyReport.objects.create(
            user=self.user,
            report_date=self.day,
            planned_work="同步到公开周报和私人草稿",
            tomorrow_plan="下一步",
            status="completed",
        )
        weekday = self.day.weekday()
        draft.refresh_from_db()
        self.assertEqual(draft.payload[f"plan{weekday}"], "同步到公开周报和私人草稿")
        self.assertEqual(draft.payload["review2"], "私人未发布风险")

    def test_daily_only_week_is_visible_without_publishing_report(self):
        other = User.objects.create_user("daily-only")
        DailyReport.objects.create(
            user=other,
            report_date=self.day,
            planned_work="只有日报时也能在周报工作区看到",
            expected_result="同步交付物",
            tomorrow_plan="下一步",
            status="completed",
        )
        self.assertFalse(WeeklyReport.objects.filter(user=other).exists())
        self.assertFalse(WeeklyDraft.objects.filter(user=other).exists())
        self.client.force_login(other)
        record = self.client.get(reverse("weekly_workspace")).json()["records"][
            self.week.isoformat()
        ]
        weekday = self.day.weekday()
        self.assertEqual(record[f"plan{weekday}"], "只有日报时也能在周报工作区看到")
        self.assertEqual(record[f"goal{weekday}"], "同步交付物")
        self.assertFalse(record["reviewDone"])

    def test_weekly_edit_updates_existing_daily(self):
        daily = DailyReport.objects.create(
            user=self.user,
            report_date=self.day,
            planned_work="日报原内容",
            tomorrow_plan="保留下一步计划",
        )
        day = self.report.day_plans.get(weekday=self.day.weekday())
        day.planned_work = "周报修改后的计划"
        day.expected_result = "周报交付物"
        day.difficulty = "周报困难"
        day.status = "completed"
        day.save()
        daily.refresh_from_db()
        self.assertEqual(daily.planned_work, "周报修改后的计划")
        self.assertEqual(daily.expected_result, "周报交付物")
        self.assertEqual(daily.difficulty, "周报困难")
        self.assertEqual(daily.status, "completed")
        self.assertEqual(daily.tomorrow_plan, "保留下一步计划")

    def test_daily_form_prefills_existing_weekly_plan(self):
        day = self.report.day_plans.get(weekday=self.day.weekday())
        day.planned_work = "周报已有的工作"
        day.expected_result = "周报已有的交付物"
        day.difficulty = "周报已有的困难"
        day.status = "partial"
        day.save()
        response = self.client.get(reverse("daily_create"), {"date": self.day})
        self.assertEqual(response.context["form"].initial["planned_work"], "周报已有的工作")
        self.assertEqual(
            response.context["form"].initial["expected_result"], "周报已有的交付物"
        )
        self.assertEqual(response.context["form"].initial["difficulty"], "周报已有的困难")
        self.assertEqual(response.context["form"].initial["status"], "partial")

    def test_next_day_plan_is_synced_and_prefilled(self):
        daily = DailyReport.objects.create(
            user=self.user,
            report_date=self.day,
            planned_work="今天的计划",
            tomorrow_plan="明天的工作计划",
            status="partial",
        )
        next_day = self.report.day_plans.get(weekday=self.day.weekday() + 1)
        self.assertEqual(next_day.planned_work, "明天的工作计划")
        next_day.planned_work = "周报里的明天计划"
        next_day.save()
        daily.refresh_from_db()
        self.assertEqual(daily.tomorrow_plan, "周报里的明天计划")
        response = self.client.get(reverse("daily_create"), {"date": self.day})
        self.assertEqual(
            response.context["form"].initial["tomorrow_plan"], "周报里的明天计划"
        )

    def test_weekend_daily_does_not_create_weekly_day(self):
        saturday = self.week + timedelta(days=5)
        DailyReport.objects.create(
            user=self.user,
            report_date=saturday,
            planned_work="周末工作",
            tomorrow_plan="下周继续",
        )
        self.assertEqual(self.report.day_plans.count(), 5)

