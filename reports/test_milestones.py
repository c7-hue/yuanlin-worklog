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
