from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import User, WeeklyDraft, WeeklyReport
from .workspace import published


class ClassicDraftTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("classic-user")
        today = timezone.localdate()
        cls.week = today - timedelta(days=today.weekday())

    def setUp(self):
        self.client.force_login(self.user)
        self.report = WeeklyReport.objects.create(
            user=self.user,
            week_start=self.week,
            coordination_needed="已发布协调事项",
            week_summary="已发布成果",
        )
        for weekday in range(5):
            self.report.day_plans.create(
                weekday=weekday,
                planned_work=f"已发布计划{weekday}",
                expected_result=f"交付物{weekday}",
                actual_completion=f"实际成果{weekday}",
                difficulty="",
                status="completed",
            )

    def classic_data(self, week_start=None):
        report = self.report
        data = {
            "week_start": (week_start or report.week_start).isoformat(),
            "coordination_needed": report.coordination_needed,
            "week_summary": report.week_summary,
            "unfinished_work": report.unfinished_work,
            "risks": report.risks,
            "support_needed": report.support_needed,
            "next_week_plan": report.next_week_plan,
            "day_plans-TOTAL_FORMS": "5",
            "day_plans-INITIAL_FORMS": "5",
            "day_plans-MIN_NUM_FORMS": "0",
            "day_plans-MAX_NUM_FORMS": "5",
        }
        for index, day in enumerate(report.day_plans.all()):
            data.update(
                {
                    f"day_plans-{index}-id": str(day.pk),
                    f"day_plans-{index}-weekday": str(day.weekday),
                    f"day_plans-{index}-planned_work": day.planned_work,
                    f"day_plans-{index}-expected_result": day.expected_result,
                    f"day_plans-{index}-actual_completion": day.actual_completion,
                    f"day_plans-{index}-difficulty": day.difficulty,
                    f"day_plans-{index}-status": day.status,
                }
            )
        return data

    def save_classic(self, data):
        return self.client.post(
            reverse("weekly_edit", args=[self.report.pk]) + "?classic=1", data
        )

    def test_classic_save_preserves_private_changes(self):
        payload = published(self.report)
        payload["review2"] = "尚未发布的私人风险"
        draft = WeeklyDraft.objects.create(
            user=self.user, week_start=self.week, payload=payload
        )
        data = self.classic_data()
        data["day_plans-0-planned_work"] = "旧版表单修改后的计划"

        response = self.save_classic(data)

        self.assertRedirects(response, reverse("dashboard"))
        draft.refresh_from_db()
        self.assertEqual(draft.payload["plan0"], "旧版表单修改后的计划")
        self.assertEqual(draft.payload["review2"], "尚未发布的私人风险")
        self.assertFalse(draft.payload["reviewDone"])
        self.assertEqual(
            self.report.day_plans.get(weekday=0).planned_work,
            "旧版表单修改后的计划",
        )

    def test_classic_save_removes_draft_without_private_changes(self):
        WeeklyDraft.objects.create(
            user=self.user, week_start=self.week, payload=published(self.report)
        )

        response = self.save_classic(self.classic_data())

        self.assertRedirects(response, reverse("dashboard"))
        self.assertFalse(WeeklyDraft.objects.exists())

    def test_moving_week_keeps_old_private_draft(self):
        payload = published(self.report)
        payload["review2"] = "旧周尚未发布的私人风险"
        draft = WeeklyDraft.objects.create(
            user=self.user, week_start=self.week, payload=payload
        )
        new_week = self.week - timedelta(days=7)

        response = self.save_classic(self.classic_data(week_start=new_week))

        self.assertRedirects(response, reverse("dashboard"))
        self.report.refresh_from_db()
        self.assertEqual(self.report.week_start, new_week)
        draft.refresh_from_db()
        self.assertEqual(draft.week_start, self.week)
        self.assertEqual(draft.payload["review2"], "旧周尚未发布的私人风险")
        self.assertEqual(draft.payload["plan0"], "")

