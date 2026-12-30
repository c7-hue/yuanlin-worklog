from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import DailyReport, User, WeeklyDraft, WeeklyReport


class WeeklyWordExportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.today = timezone.localdate()
        cls.week = cls.today - timedelta(days=cls.today.weekday())
        cls.member = User.objects.create_user("word-member", display_name="张文婕")
        cls.daily_member = User.objects.create_user("daily-member", display_name="杨傲")
        cls.empty_member = User.objects.create_user("empty-member", display_name="马若阳")
        weekly = WeeklyReport.objects.create(
            user=cls.member,
            week_start=cls.week,
            week_summary="公开复盘内容",
            coordination_needed="公开协调事项",
        )
        weekly.day_plans.create(
            weekday=0,
            planned_work="公开周计划",
            expected_result="公开交付物",
            difficulty="公开困难",
            status="completed",
        )
        DailyReport.objects.create(
            user=cls.daily_member,
            report_date=cls.week,
            planned_work="仅有日报时也能导出",
            expected_result="日报交付物",
            tomorrow_plan="次日计划",
        )
        WeeklyDraft.objects.create(
            user=cls.daily_member,
            week_start=cls.week,
            payload={"review2": "私人草稿不能进入团队导出"},
        )

    def setUp(self):
        self.client.force_login(self.member)

    def test_every_member_has_an_independent_word_button(self):
        response = self.client.get(
            reverse("team_weekly"), {"week": self.week.isoformat()}
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["word_rows"]), 3)
        self.assertEqual(
            response.content.decode().count("data-export-weekly-word="), 3
        )
        for member in (self.member, self.daily_member, self.empty_member):
            self.assertContains(
                response, f'data-export-weekly-word="{member.id}"'
            )
        self.assertContains(response, "weekly/word-template.js")
        self.assertContains(response, "reports/team-weekly-export.js")

    def test_word_payload_uses_published_data_and_daily_fallback(self):
        response = self.client.get(
            reverse("team_weekly"), {"week": self.week.isoformat()}
        )
        rows = {row["name"]: row for row in response.context["word_rows"]}

        self.assertEqual(rows["张文婕"]["data"]["plan0"], "公开周计划")
        self.assertEqual(rows["张文婕"]["data"]["review0"], "公开复盘内容")
        self.assertEqual(rows["杨傲"]["data"]["plan0"], "仅有日报时也能导出")
        self.assertEqual(rows["杨傲"]["data"]["goal0"], "日报交付物")
        self.assertEqual(rows["马若阳"]["data"]["planDone"], False)
        self.assertNotIn("私人草稿不能进入团队导出", response.content.decode())

    def test_export_buttons_require_login(self):
        self.client.logout()
        response = self.client.get(reverse("team_weekly"))
        self.assertEqual(response.status_code, 302)
