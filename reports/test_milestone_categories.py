import json
from datetime import date

from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from .models import Milestone, User


class CategoryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_superuser("owner")
        cls.manager = User.objects.create_user("manager")
        cls.manager.groups.add(Group.objects.get(name="汇报管理员"))
        cls.engineer = User.objects.create_user("engineer", job_title="软件工程师")

    def test_private_items_stay_out_of_reports_and_staff_routes(self):
        for category in ["software", "hardware", "company"]:
            item = Milestone.objects.create(title=f"task-{category}", category=category, date=date(2027, 1, 4))
            item.assignees.add(self.manager)
        Milestone.objects.create(title="secret-pending", category="company")
        for who in [self.owner, self.manager, self.engineer]:
            self.client.force_login(who)
            page = self.client.get(reverse("milestones"))
            self.assertContains(page, "task-hardware")
            self.assertContains(page, "task-software")
            self.assertContains(page, "task-company", count=int(who != self.engineer))
            self.assertContains(self.client.get(reverse("milestones"), {"pending": "1"}),
                                "secret-pending", count=int(who != self.engineer))
            records = str(self.client.get(reverse("weekly_workspace")).json())
            self.assertNotIn("task-company", records)
        self.assertEqual(self.client.get(reverse("milestones"), {"category": "company"}).status_code, 403)
        self.assertEqual(self.client.get(reverse("milestone_import")).status_code, 403)
        item.assignees.add(self.engineer)
        self.assertEqual(self.client.post(reverse("milestone_complete", args=[item.pk])).status_code, 403)

    def test_pending_to_scheduled(self):
        self.client.force_login(self.owner)
        data = dict(title="测试工作", category="hardware", assignees=[self.engineer.pk], status="planned")
        self.client.post(reverse("milestone_create"), data)
        item = Milestone.objects.get()
        self.client.force_login(self.engineer)
        self.assertNotContains(self.client.get(reverse("milestones")), data["title"])
        self.assertContains(self.client.get(reverse("milestones"), {"pending": "1"}), data["title"])
        self.assertFalse(self.client.get(reverse("weekly_workspace")).json()["records"])
        self.assertEqual(self.client.post(reverse("milestone_complete", args=[item.pk])).status_code, 403)
        self.client.force_login(self.owner)
        self.client.post(reverse("milestone_edit", args=[item.pk]), dict(data, date="2027-01-04"))
        self.client.force_login(self.engineer)
        self.assertIn(data["title"], str(self.client.get(reverse("weekly_workspace")).json()["records"]))

    def test_snapshot_import_once(self):
        self.client.force_login(self.owner)
        groups = [["甲 12.30", "#abc", [["测试", [["任务", "描述"]]]]],
                  ["乙", "#abc", [["第二项1.2", []], ["未定", []]]]]
        body = json.dumps([[["演示", "项目"], groups, []]])
        for _ in range(2):
            file = SimpleUploadedFile("map.html", f'<script id="snapshot">{body}</script>'.encode())
            response = self.client.post(reverse("milestone_import"),
                                        dict(file=file, engineer=self.engineer.pk, year=2026))
            self.assertEqual(response.status_code, 302)
        items = self.engineer.assigned_milestones.all()
        self.assertEqual(items.count(), 3)
        self.assertIsNone(items.get(title="未定").date)
        self.assertEqual(items.get(title="第二项").date, date(2027, 1, 2))
