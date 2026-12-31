from datetime import timedelta

from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import User, WeeklyDraft, WeeklyReport, WeeklyDayPlan


class WorkspaceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("owner", display_name="本人")
        cls.other = User.objects.create_user("other")
        today = timezone.localdate()
        cls.week = today - timedelta(days=today.weekday())
        cls.url = reverse("weekly_workspace")

    def setUp(self):
        self.client.force_login(self.user)
        self.data = {"plan0": "确认外壳尺寸", "goal0": "尺寸图", "issue0": "等待供应商",
                     "actual0": "核实四组数字", "review0": "确认首版", "state0": "1",
                     "review2": "未公开的风险", "help": "硬件同事周三前确认"}
        self.version = "|"

    def send(self, action="draft", week=None, **extra):
        payload = {"action": action, "week": str(week or self.week), "data": self.data,
                   "version": self.version, **extra}
        response = self.client.post(self.url, payload, content_type="application/json")
        if response.status_code == 200:
            self.version = response.json()["version"]
        return response

    def test_require_login_and_csrf(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)
        browser = Client(enforce_csrf_checks=True)
        browser.force_login(self.user)
        self.assertEqual(browser.post(self.url).status_code, 403)
        response = browser.get(reverse("weekly_create"))
        self.assertContains(response, "周一计划")
        self.assertContains(response, "周五复盘")
        self.assertContains(response, "weekly/adapter")
        csrf = browser.cookies["csrftoken"].value
        payload = {"week": str(self.week), "action": "draft", "data": self.data}
        self.assertEqual(browser.post(self.url, payload, content_type="application/json",
                                      HTTP_X_CSRFTOKEN=csrf).status_code, 200)

    def test_autosave_publishes_to_the_team(self):
        self.assertEqual(self.send(user=self.other.pk).status_code, 200)
        report = WeeklyReport.objects.get()
        self.assertEqual(report.user, self.user)
        # Fully shared after autosave: no residual private copy remains.
        self.assertFalse(WeeklyDraft.objects.exists())
        self.assertEqual(self.client.get(self.url).json()["records"][str(self.week)]["plan0"], "确认外壳尺寸")
        self.client.force_login(self.other)
        page = self.client.get(reverse("team_weekly"))
        self.assertContains(page, "确认外壳尺寸")
        self.assertContains(page, "硬件同事周三前确认")
        self.assertContains(page, "未公开的风险")
        self.assertEqual(self.client.get(self.url).json()["records"], {})

    def test_future_week_review_stays_private_until_the_week(self):
        future = self.week + timedelta(days=7)
        response = self.send(week=future)
        self.assertEqual(response.status_code, 200)
        report = WeeklyReport.objects.get(week_start=future)
        # Plans are shared immediately; review notes for a future week stay private.
        self.assertEqual(report.day_plans.get(weekday=0).planned_work, "确认外壳尺寸")
        self.assertEqual(report.week_summary, "")
        self.assertEqual(report.risks, "")
        self.assertIsNone(report.review_date)
        draft = WeeklyDraft.objects.get(week_start=future)
        self.assertEqual(draft.payload["review2"], "未公开的风险")
        self.assertFalse(response.json()["reviewDone"])
        self.client.force_login(self.other)
        page = self.client.get(reverse("team_weekly"), {"week": str(future)})
        self.assertContains(page, "确认外壳尺寸")
        self.assertNotContains(page, "未公开的风险")

    def test_publish_in_two_steps(self):
        self.assertTrue(self.send("plan").json()["planDone"])
        report = WeeklyReport.objects.get()
        self.assertEqual(report.day_plans.count(), 5)
        self.assertEqual(report.day_plans.first().status, "completed")
        self.assertEqual(report.week_summary, "")
        self.assertEqual(report.day_plans.first().actual_completion, "")
        self.client.force_login(self.other)
        page = self.client.get(reverse("team_weekly"))
        self.assertContains(page, "确认外壳尺寸")
        self.assertContains(page, "硬件同事周三前确认")
        self.assertNotContains(page, "未公开的风险")
        self.assertEqual(self.client.get(reverse("weekly_edit", args=[report.pk])).status_code, 404)
        self.client.force_login(self.user)
        self.data["plan0"] = "不应自动公开"
        self.data["date"] = str(self.week + timedelta(days=4))
        self.assertTrue(self.send("review").json()["reviewDone"])
        report.refresh_from_db()
        self.assertEqual(report.week_summary, "确认首版")
        self.assertEqual(report.day_plans.first().planned_work, "确认外壳尺寸")
        self.assertEqual(report.day_plans.first().actual_completion, "核实四组数字")
        self.assertEqual(report.review_date, self.week + timedelta(days=4))
        self.assertEqual(self.send("review").status_code, 200)
        self.assertEqual(WeeklyReport.objects.count(), 1)
        self.assertEqual(WeeklyDayPlan.objects.count(), 5)

    def test_invalid_date_and_status(self):
        self.assertEqual(self.send(week=self.week + timedelta(days=1)).status_code, 400)
        self.assertEqual(self.send("review", self.week + timedelta(days=7)).status_code, 400)
        self.assertEqual(self.send("plan", data={"plan0": "test", "state0": "7"}).status_code, 400)
        self.assertEqual(self.send("review", data={}).status_code, 400)
        self.assertFalse(WeeklyReport.objects.exists())

    def test_old_report_and_conflicting_week(self):
        old = WeeklyReport.objects.create(user=self.user, week_start=self.week, week_summary="旧版总结")
        old.day_plans.create(weekday=2, planned_work="旧版计划")
        loaded = self.client.get(self.url).json()
        key = str(self.week)
        self.assertEqual(loaded["records"][key]["plan2"], "旧版计划")
        self.assertEqual(loaded["records"][key]["review0"], "旧版总结")
        self.assertEqual(self.send("plan").status_code, 409)
        self.assertEqual(self.send("plan", version=loaded["versions"][key]).status_code, 200)
        old.refresh_from_db()
        self.assertEqual(old.week_summary, "旧版总结")

    def test_delete_removes_private_copy(self):
        self.send("plan")
        self.client.post(reverse("weekly_delete", args=[WeeklyReport.objects.get().pk]))
        self.assertEqual(self.client.get(self.url).json()["records"], {})

    def test_review_only_and_four_states(self):
        self.data.update({f"state{i}": str(i + 1) for i in range(4)})
        self.assertEqual(self.send("review").status_code, 200)
        values = list(WeeklyDayPlan.objects.values_list("status", flat=True))
        self.assertEqual(values[:4], ["completed", "partial", "not_done", "adjusted"])
        self.assertEqual(WeeklyDayPlan.objects.first().planned_work, "")
        self.assertTrue(self.send("plan").json()["reviewDone"])
