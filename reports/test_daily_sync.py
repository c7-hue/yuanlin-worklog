import json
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

    def test_daily_save_overrides_same_day_and_next_day_draft_values(self):
        draft = WeeklyDraft.objects.create(
            user=self.user,
            week_start=self.week,
            payload={
                **published(self.report),
                "goal0": "草稿里的旧交付物",
                "plan1": "草稿里的旧次日计划",
                "review2": "仍需保留的私人复盘",
            },
        )

        DailyReport.objects.create(
            user=self.user,
            report_date=self.week,
            planned_work="日报里的最新工作",
            expected_result="日报里的最新交付物",
            tomorrow_plan="日报里的最新次日计划",
            difficulty="日报里的最新困难",
            status="partial",
        )

        draft.refresh_from_db()
        self.assertEqual(draft.payload["plan0"], "日报里的最新工作")
        self.assertEqual(draft.payload["goal0"], "日报里的最新交付物")
        self.assertEqual(draft.payload["issue0"], "日报里的最新困难")
        self.assertEqual(draft.payload["state0"], "2")
        self.assertEqual(draft.payload["plan1"], "日报里的最新次日计划")
        self.assertEqual(draft.payload["review2"], "仍需保留的私人复盘")

    def test_existing_and_new_daily_forms_read_the_same_draft(self):
        daily = DailyReport.objects.create(
            user=self.user,
            report_date=self.week,
            planned_work="日报里的旧工作",
            expected_result="日报里的旧交付物",
            tomorrow_plan="日报里的旧次日计划",
        )
        WeeklyDraft.objects.create(
            user=self.user,
            week_start=self.week,
            payload={
                **published(self.report),
                "plan0": "周报草稿里的工作",
                "goal0": "周报草稿里的交付物",
                "issue0": "周报草稿里的困难",
                "state0": "2",
                "plan1": "周报草稿里的次日计划",
            },
        )

        existing = self.client.get(reverse("daily_edit", args=[daily.pk]))
        new = self.client.get(reverse("daily_create"), {"date": self.week})

        for field in (
            "planned_work",
            "expected_result",
            "tomorrow_plan",
            "difficulty",
            "status",
        ):
            self.assertEqual(
                existing.context["form"].initial[field],
                new.context["form"].initial[field],
            )
        self.assertEqual(
            existing.context["form"].initial["expected_result"],
            "周报草稿里的交付物",
        )
        self.assertEqual(
            existing.context["form"].initial["tomorrow_plan"],
            "周报草稿里的次日计划",
        )

    def test_clearing_daily_next_plan_updates_weekly_and_draft(self):
        draft = WeeklyDraft.objects.create(
            user=self.user,
            week_start=self.week,
            payload={**published(self.report), "review2": "保留私人复盘"},
        )
        daily = DailyReport.objects.create(
            user=self.user,
            report_date=self.week,
            planned_work="今天的工作",
            tomorrow_plan="暂时填写的次日计划",
        )

        daily.tomorrow_plan = ""
        daily.save()

        draft.refresh_from_db()
        self.assertEqual(draft.payload["plan1"], "")
        self.assertEqual(self.report.day_plans.get(weekday=1).planned_work, "")
        self.assertEqual(draft.payload["review2"], "保留私人复盘")

    def test_cross_day_plan_updates_neighbouring_daily_in_both_directions(self):
        monday = DailyReport.objects.create(
            user=self.user,
            report_date=self.week,
            planned_work="周一工作",
            tomorrow_plan="周二的初始计划",
        )
        tuesday = DailyReport.objects.create(
            user=self.user,
            report_date=self.week + timedelta(days=1),
            planned_work="周二工作",
            tomorrow_plan="周三计划",
        )

        monday.tomorrow_plan = "从周一日报修改的周二计划"
        monday.save()
        tuesday.refresh_from_db()
        self.assertEqual(tuesday.planned_work, "从周一日报修改的周二计划")

        tuesday.planned_work = "从周二日报修改的当天计划"
        tuesday.save()
        monday.refresh_from_db()
        self.assertEqual(monday.tomorrow_plan, "从周二日报修改的当天计划")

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

    def test_daily_form_prefers_private_weekly_draft(self):
        payload = {
            **published(self.report),
            "plan0": "草稿中的当天工作",
            "goal0": "草稿中的交付物",
            "issue0": "草稿中的困难",
            "state0": "2",
            "plan1": "草稿中的次日计划",
        }
        WeeklyDraft.objects.create(
            user=self.user, week_start=self.week, payload=payload
        )

        response = self.client.get(reverse("daily_create"), {"date": self.week})

        initial = response.context["form"].initial
        self.assertEqual(initial["planned_work"], "草稿中的当天工作")
        self.assertEqual(initial["expected_result"], "草稿中的交付物")
        self.assertEqual(initial["difficulty"], "草稿中的困难")
        self.assertEqual(initial["status"], "partial")
        self.assertEqual(initial["tomorrow_plan"], "草稿中的次日计划")

    def test_draft_save_syncs_existing_daily_and_publishes(self):
        daily = DailyReport.objects.create(
            user=self.user,
            report_date=self.week,
            planned_work="日报旧内容",
            expected_result="旧交付物",
            tomorrow_plan="旧次日计划",
            difficulty="旧困难",
            status="completed",
        )
        payload = {
            **published(self.report),
            "plan0": "周报草稿的新工作内容",
            "goal0": "周报草稿的新交付物",
            "issue0": "周报草稿的新困难",
            "state0": "2",
            "plan1": "周报草稿的新次日计划",
        }
        loaded = self.client.get(reverse("weekly_workspace")).json()

        response = self.client.post(
            reverse("weekly_workspace"),
            json.dumps(
                {
                    "week": self.week.isoformat(),
                    "action": "draft",
                    "data": payload,
                    "version": loaded["versions"][self.week.isoformat()],
                }
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        daily.refresh_from_db()
        self.assertEqual(daily.planned_work, "周报草稿的新工作内容")
        self.assertEqual(daily.expected_result, "周报草稿的新交付物")
        self.assertEqual(daily.difficulty, "周报草稿的新困难")
        self.assertEqual(daily.status, "partial")
        self.assertEqual(daily.tomorrow_plan, "周报草稿的新次日计划")
        # Autosave publishes immediately: the team sees the saved content.
        self.report.refresh_from_db()
        current = published(self.report)
        self.assertEqual(current["plan0"], "周报草稿的新工作内容")
        self.assertEqual(current["goal0"], "周报草稿的新交付物")
        self.assertEqual(current["issue0"], "周报草稿的新困难")
        self.assertEqual(current["plan1"], "周报草稿的新次日计划")
        self.assertEqual(self.report.day_plans.get(weekday=0).status, "partial")
        self.assertFalse(WeeklyDraft.objects.exists())
        self.assertEqual(WeeklyReport.objects.count(), 1)
        self.assertEqual(DailyReport.objects.count(), 1)

    def test_clearing_next_day_draft_clears_existing_daily_next_plan(self):
        daily = DailyReport.objects.create(
            user=self.user,
            report_date=self.week,
            planned_work="今天的工作",
            tomorrow_plan="需要撤掉的次日计划",
        )
        payload = {**published(self.report), "plan1": ""}
        loaded = self.client.get(reverse("weekly_workspace")).json()

        response = self.client.post(
            reverse("weekly_workspace"),
            json.dumps(
                {
                    "week": self.week.isoformat(),
                    "action": "draft",
                    "data": payload,
                    "version": loaded["versions"][self.week.isoformat()],
                }
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        daily.refresh_from_db()
        self.assertEqual(daily.tomorrow_plan, "")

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

