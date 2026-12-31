from django.test import TestCase
from django.urls import reverse

from .models import Milestone, User


class MilestoneTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_superuser("founder")
        cls.member = User.objects.create_user("colleague")
        cls.data = dict(title="样机测试", date="2025-01-02", status="active", details="验证续航")

    def test_owner_workflow_and_filters(self):
        self.client.force_login(self.owner)
        self.assertRedirects(self.client.post(reverse("milestone_create"), self.data), reverse("milestones"))
        item = Milestone.objects.get()
        self.assertEqual(item.creator, self.owner)
        edit = reverse("milestone_edit", args=[item.pk])
        self.assertContains(self.client.get(edit), "2025-01-02")
        self.client.post(edit, dict(self.data, status="done"))
        self.assertNotContains(self.client.get(reverse("milestones"), {"status": "active"}), "样机测试")
        self.assertContains(self.client.get(reverse("milestones"), {"status": "done"}), "样机测试")
        delete = reverse("milestone_delete", args=[item.pk])
        self.assertEqual(self.client.get(delete).status_code, 405)
        self.client.post(delete)
        self.assertFalse(Milestone.objects.exists())

    def test_team_read_only(self):
        item = Milestone.objects.create(creator=self.owner, **self.data)
        self.assertEqual(self.client.get(reverse("milestones")).status_code, 302)
        self.client.force_login(self.member)
        response = self.client.get(reverse("milestones"))
        self.assertContains(response, "验证续航")
        self.assertNotContains(response, "新增里程碑")
        for action in ("create", "edit", "delete"):
            url = reverse("milestone_" + action, args=[] if action == "create" else [item.pk])
            self.assertEqual(self.client.post(url, self.data).status_code, 403)

    def test_future_achievement_rejected(self):
        self.client.force_login(self.owner)
        response = self.client.post(reverse("milestone_create"), dict(self.data, status="done", date="2999-12-31"))
        self.assertContains(response, "实际达成日期")
        self.assertFalse(Milestone.objects.exists())


class AssignmentTests(TestCase):
    def setUp(self):
        from datetime import date
        self.owner = User.objects.create_superuser("ceo", job_title="CEO")
        self.cto = User.objects.create_user("cto", job_title="CTO")
        self.other = User.objects.create_user("engineer")
        self.day = date(2026, 12, 31)
        self.week = date(2026, 12, 28)
        self.data = dict(title="确认首版产品方案", date=self.day, status="active",
                         assignees=[self.owner.pk, self.cto.pk])

    def assign(self, **kwargs):
        self.client.force_login(self.owner)
        item = Milestone.objects.first()
        url = reverse("milestone_edit", args=[item.pk]) if item else reverse("milestone_create")
        self.assertEqual(self.client.post(url, dict(self.data, **kwargs)).status_code, 302)

    def test_only_two_assignees_see_task_without_fake_submissions(self):
        self.assign()
        self.assign()
        for user in (self.owner, self.cto, self.other):
            self.client.force_login(user)
            expected = int(user != self.other)
            form = self.client.get(reverse("daily_create"), {"date": self.day}).context["form"]
            week = self.client.get(reverse("weekly_workspace")).json()["records"].get(str(self.week), {})
            self.assertEqual(form["planned_work"].value().count("确认首版产品方案"), expected)
            self.assertEqual(week.get("plan3", "").count("确认首版产品方案"), expected)
            self.assertFalse(user.daily_reports.exists())
            self.assertFalse(user.weekly_reports.exists())
            self.assertContains(self.client.get(reverse("milestones")), "查看当周计划", count=expected)

    def test_reassign_move_and_delete_preserve_personal_notes(self):
        daily = self.cto.daily_reports.create(report_date=self.day, planned_work="个人事项", status="partial")
        report = self.cto.weekly_reports.create(week_start=self.week)
        plan = report.day_plans.create(weekday=3, planned_work="个人事项", status="partial")
        draft = self.cto.weekly_drafts.create(week_start=self.week, payload={"plan3":"私有草稿","review1":"保留"})
        self.assign()
        for row in (daily, plan, draft):
            row.refresh_from_db()
        self.assertIn("确认首版产品方案", daily.planned_work)
        self.assertIn("确认首版产品方案", plan.planned_work)
        self.assertIn("确认首版产品方案", draft.payload["plan3"])
        self.assign(date="2027-01-01", title="修改产品方案", assignees=[self.cto.pk])
        for row in (daily, plan, draft):
            row.refresh_from_db()
        self.assertIn("个人事项", daily.planned_work)
        self.assertNotIn("确认首版产品方案", daily.planned_work)
        self.assertIn("修改产品方案", daily.planned_work)
        self.assertEqual(daily.status, "partial")
        self.assertIn("个人事项", plan.planned_work)
        self.assertIn("修改产品方案", plan.planned_work)
        self.assertIn("私有草稿", draft.payload["plan3"])
        self.assertIn("修改产品方案", draft.payload["plan3"])
        self.assertEqual(draft.payload["review1"], "保留")
        self.assertIn("修改产品方案", draft.payload["plan4"])
        self.client.post(reverse("milestone_delete", args=[Milestone.objects.get().pk]))
        draft.refresh_from_db()
        self.assertEqual(draft.payload["plan4"], "")

    def test_employee_edits_and_previous_day_sync_keep_assignment(self):
        self.assign()
        daily = self.cto.daily_reports.create(report_date=self.day, planned_work="研发记录", status="partial")
        self.assertIn("确认首版产品方案", daily.planned_work)
        self.cto.daily_reports.create(report_date="2026-12-30", planned_work="评审", tomorrow_plan="明天联调", status="partial")
        daily.refresh_from_db()
        self.assertIn("明天联调", daily.planned_work)
        self.assertEqual(daily.planned_work.count("确认首版产品方案"), 1)
        daily.planned_work += " 补充说明"
        daily.save()
        self.assign(assignees=[self.owner.pk])
        daily.refresh_from_db()
        self.assertNotIn("确认首版产品方案", daily.planned_work)
        self.assertIn("补充说明", daily.planned_work)

    def test_weekend_uses_preceding_workdays(self):
        self.client.force_login(self.owner)
        response = self.client.post(reverse("milestone_create"), dict(self.data, date="2027-01-02"))
        self.assertEqual(response.status_code, 302)
        week = self.client.get(reverse("weekly_workspace")).json()["records"][str(self.week)]
        self.assertTrue(all("确认首版产品方案" in week[f"plan{i}"] for i in (2, 3, 4)))

    def confirm(self, url, action="complete"):
        response = self.client.post(url, {"action": action})
        return self.client.post(url, {"token": response.context["token"], "ack": "yes", "action": action})

    def test_three_workdays_and_team_completion(self):
        from datetime import date
        from unittest.mock import patch

        self.assign()
        item = Milestone.objects.get()
        url = reverse("milestone_complete", args=[item.pk])
        for user in (self.owner, self.cto):
            self.client.force_login(user)
            records = self.client.get(reverse("weekly_workspace")).json()["records"]
            self.assertEqual(set(records[str(self.week)]) & {f"plan{i}" for i in range(5)},
                             {"plan1", "plan2", "plan3"})
            self.assertContains(self.client.get(reverse("milestones")), "确认完成任务")
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.assertNotContains(self.client.get(reverse("milestones")), "确认完成任务")
        self.client.force_login(self.cto)
        self.assertEqual(self.client.get(url).status_code, 405)
        with patch("reports.milestones.timezone.localdate", return_value=date(2026, 12, 29)):
            self.assertEqual(self.confirm(url).status_code, 302)
        self.client.force_login(self.owner)
        self.client.post(url)
        item.refresh_from_db()
        self.assertEqual(item.completed_by, self.cto)
        self.assertEqual(item.completed_on, date(2026, 12, 29))
        self.assertEqual(item.status, "done")
        self.assertEqual(item.date, self.day)
        for user in (self.owner, self.cto):
            self.client.force_login(user)
            week = self.client.get(reverse("weekly_workspace")).json()["records"][str(self.week)]
            self.assertIn("确认首版产品方案", week["plan1"])
            self.assertNotIn("确认首版产品方案", week.get("plan2", ""))
            self.assertNotIn("确认首版产品方案", week.get("plan3", ""))
            self.assertNotContains(self.client.get(reverse("milestones")), "确认完成任务")

    def test_cross_week_completion_preserves_other_plans_and_notes(self):
        from datetime import date
        from unittest.mock import patch

        self.assign(date="2027-01-04")
        self.client.force_login(self.owner)
        records = self.client.get(reverse("weekly_workspace")).json()["records"]
        for week, key in [("2026-12-28", "plan3"), ("2026-12-28", "plan4"), ("2027-01-04", "plan0")]:
            self.assertIn("确认首版产品方案", records[week][key])
        item = Milestone.objects.get()
        report = self.owner.weekly_reports.create(week_start=self.week)
        plan = report.day_plans.create(weekday=4, planned_work="个人工作")
        draft = self.owner.weekly_drafts.create(week_start=self.week, payload={"plan4": "私人草稿"})
        daily = self.owner.daily_reports.create(report_date=self.day, planned_work="当天记录", status="partial",
                                                 tomorrow_plan="个人工作")
        self.client.force_login(self.cto)
        with patch("reports.milestones.timezone.localdate", return_value=self.day):
            self.confirm(reverse("milestone_complete", args=[item.pk]))
        for row in (plan, draft, daily):
            row.refresh_from_db()
        self.assertEqual(plan.planned_work, "个人工作")
        self.assertNotIn("确认首版产品方案", draft.payload["plan4"])
        self.assertIn("当天记录", daily.planned_work)
        self.assertIn("确认首版产品方案", daily.planned_work)
        self.assertNotIn("确认首版产品方案", daily.tomorrow_plan)
        self.assertNotIn("2027-01-04", self.client.get(reverse("weekly_workspace")).json()["records"])

    def test_mistap_and_undo(self):
        from datetime import date
        from unittest.mock import patch

        self.assign()
        item = Milestone.objects.get()
        url = reverse("milestone_complete", args=[item.pk])
        self.client.force_login(self.cto)
        with patch("reports.milestones.timezone.localdate", return_value=date(2026, 12, 29)):
            page = self.client.post(url)
            self.assertContains(page, "确认全员完成")
            self.assertContains(page, item.title)
            item.refresh_from_db()
            self.assertIsNone(item.completed_on)
            self.client.post(url, {"token": page.context["token"]})
            item.refresh_from_db()
            self.assertIsNone(item.completed_on)
            self.confirm(url)
            self.assertContains(self.client.get(reverse("milestones")), "撤销完成")
            self.client.force_login(self.other)
            self.assertEqual(self.client.post(url, {"action":"undo"}).status_code, 403)
            self.client.force_login(self.cto)
            self.confirm(url, "undo")
            item.refresh_from_db()
            self.assertEqual(item.status, "active")
            self.assertIsNone(item.completed_by)
            for user in (self.owner, self.cto):
                self.client.force_login(user)
                week = self.client.get(reverse("weekly_workspace")).json()["records"][str(self.week)]
                self.assertEqual(week["plan3"].count(item.title), 1)

    def test_stale_confirmation_is_rejected(self):
        self.assign()
        item = Milestone.objects.get()
        url = reverse("milestone_complete", args=[item.pk])
        token = self.client.post(url).context["token"]
        item.title = "变更后的任务"
        item.save()
        self.client.post(url, {"token": token, "ack": "yes"})
        item.refresh_from_db()
        self.assertIsNone(item.completed_on)
