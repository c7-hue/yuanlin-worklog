from django.test import TestCase
from django.urls import reverse

from .models import User


class AccountTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            username="account-user", password="old-secure-password", display_name="测试成员"
        )

    def setUp(self):
        self.client.force_login(self.user)

    def test_account_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse("account"))
        self.assertEqual(response.status_code, 302)

    def test_account_page_shows_profile_and_password_form(self):
        response = self.client.get(reverse("account"))
        self.assertContains(response, "测试成员")
        self.assertContains(response, "当前密码")
        self.assertContains(response, "确认新密码")

    def test_change_password_keeps_session_and_uses_new_password(self):
        response = self.client.post(
            reverse("account"),
            {
                "old_password": "old-secure-password",
                "new_password1": "new-secure-password-2026",
                "new_password2": "new-secure-password-2026",
            },
        )
        self.assertRedirects(response, reverse("account"))
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 200)
        self.assertTrue(self.client.login(
            username="account-user", password="new-secure-password-2026"
        ))

    def test_wrong_old_password_is_rejected(self):
        response = self.client.post(
            reverse("account"),
            {
                "old_password": "wrong-password",
                "new_password1": "new-secure-password-2026",
                "new_password2": "new-secure-password-2026",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.assertTrue(self.client.login(
            username="account-user", password="old-secure-password"
        ))

    def test_update_profile_department_and_job_title(self):
        response = self.client.post(
            reverse("account"),
            {
                "action": "profile",
                "display_name": "新姓名",
                "department": "软件部",
                "job_title": "软件工程师",
            },
        )
        self.assertRedirects(response, reverse("account"))
        self.user.refresh_from_db()
        self.assertEqual(self.user.display_name, "新姓名")
        self.assertEqual(self.user.department, "软件部")
        self.assertEqual(self.user.job_title, "软件工程师")

