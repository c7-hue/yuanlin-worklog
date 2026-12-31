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
        self.assertContains(response, "绑定邮箱")
        self.assertContains(response, "未填写", count=2)
        self.assertNotContains(response, "data-invalid")

    def test_invalid_profile_only_opens_profile_editor(self):
        response = self.client.post(reverse("account"), {
            "action": "profile", "department": "研" * 51,
        })
        self.assertTrue(response.context["profile_form"].has_error("department", "max_length"))
        self.assertFalse(response.context["form"].is_bound)
        self.assertContains(response, 'aria-labelledby="profile-title" data-invalid')
        self.assertContains(response, "data-invalid", count=1)

    def test_invalid_email_only_opens_email_editor(self):
        response = self.client.post(reverse("bind_email"), {
            "email": "new@example.com", "code": "12",
        })
        self.assertContains(response, 'aria-labelledby="email-title" data-invalid')
        self.assertContains(response, "data-invalid", count=1)
        self.assertContains(response, 'value="new@example.com"')
        self.assertContains(response, f'action="{reverse("account")}"', count=2)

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
        self.assertContains(response, 'aria-labelledby="password-title" data-invalid')
        self.assertContains(response, "data-invalid", count=1)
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

