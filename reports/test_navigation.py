from django.test import TestCase
from django.urls import reverse

from .models import User


class NavigationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.employee = User.objects.create_user("employee-nav")
        cls.owner = User.objects.create_superuser("owner-nav")

    def test_all_employees_see_the_same_feature_navigation(self):
        labels = (
            "工作台",
            "汇报中心",
            "采购审批",
            "写日报",
            "每周计划",
            "团队日报",
            "团队周报",
            "创业里程碑",
            "历史记录",
            "个人中心",
            "退出",
        )
        paths = (reverse("dashboard"), reverse("center"), reverse("weekly_create"))
        for user in (self.employee, self.owner):
            self.client.force_login(user)
            for path in paths:
                with self.subTest(user=user.username, path=path):
                    response = self.client.get(path)
                    for label in labels:
                        self.assertContains(response, label)
                    nav = response.content.decode().split("<nav ", 1)[1].split("</nav>", 1)[0]
                    positions = [nav.index(label) for label in ("团队周报", "创业里程碑", "历史记录", "个人中心")]
                    self.assertEqual(positions, sorted(positions))

    def test_admin_navigation_is_only_shown_to_administrators(self):
        self.client.force_login(self.employee)
        response = self.client.get(reverse("dashboard"))
        self.assertNotContains(response, "管理后台")
        self.client.force_login(self.owner)
        response = self.client.get(reverse("dashboard"))
        self.assertContains(response, "管理后台")
