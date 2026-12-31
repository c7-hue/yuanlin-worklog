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
        self.assertEqual(daily.planned_work, "个人事项")
        self.assertEqual(daily.status, "partial")
        self.assertEqual(plan.planned_work, "个人事项")
        self.assertEqual(draft.payload["plan3"], "私有草稿")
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

    def test_weekend_requires_no_assignment(self):
        self.client.force_login(self.owner)
        response = self.client.post(reverse("milestone_create"), dict(self.data, date="2027-01-02"))
        self.assertContains(response, "请为负责人选择工作日")
        self.assertFalse(Milestone.objects.exists())
