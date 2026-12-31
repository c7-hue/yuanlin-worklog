import re

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from .auth_forms import EmailBindForm
from .models import EmailVerification, EmployeeInvitation, User


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    EMAIL_DEV_SHOW_CODE=False,
)
class EmailAuthTests(TestCase):
    def request_code(self, email, purpose):
        response = self.client.post(
            reverse("email_code"),
            {"email": email, "purpose": purpose},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        return re.search(r"验证码：(\d{6})", mail.outbox[-1].body).group(1)

    def test_register_with_email_code_and_login_by_email(self):
        email = "newmember@qq.com"
        EmployeeInvitation.objects.create(
            email=email,
            code="test-company-invite",
            invited_by=User.objects.create_superuser("inviter"),
        )
        code = self.request_code(email, "register")
        response = self.client.post(
            reverse("register"),
            {
                "display_name": "新成员",
                "invite_code": "test-company-invite",
                "email": email,
                "code": code,
                "password1": "secure-register-2026",
                "password2": "secure-register-2026",
            },
        )
        self.assertRedirects(response, reverse("dashboard"))
        user = User.objects.get(email=email)
        self.assertEqual(user.username, email)
        self.assertEqual(user.display_name, "新成员")
        self.client.logout()
        self.assertTrue(self.client.login(username=email, password="secure-register-2026"))

    def test_reset_password_with_163_email(self):
        email = "member@163.com"
        User.objects.create_user(
            username="member163",
            email=email,
            password="old-secure-password",
        )
        code = self.request_code(email, "reset")
        response = self.client.post(
            reverse("password_reset"),
            {
                "email": email,
                "code": code,
                "password1": "new-secure-password-2026",
                "password2": "new-secure-password-2026",
            },
        )
        self.assertRedirects(response, reverse("login"))
        self.assertTrue(self.client.login(username=email, password="new-secure-password-2026"))

    def test_code_is_single_use_and_rate_limited(self):
        email = "once@qq.com"
        code = self.request_code(email, "register")
        response = self.client.post(
            reverse("email_code"),
            {"email": email, "purpose": "register"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 429)
        self.assertEqual(EmailVerification.objects.filter(email=email).count(), 1)

    def test_reset_unknown_email_does_not_send_email(self):
        response = self.client.post(
            reverse("email_code"),
            {"email": "unknown@qq.com", "purpose": "reset"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 0)

    def test_auth_pages_render(self):
        self.assertContains(self.client.get(reverse("register")), "邮箱验证码")
        self.assertContains(self.client.get(reverse("password_reset")), "找回密码")
        self.assertContains(self.client.get(reverse("login")), "账号或邮箱")

    def test_email_inputs_have_form_control_style(self):
        user = User.objects.create_user("style-user")
        form = EmailBindForm(user)
        self.assertEqual(form.fields["email"].widget.attrs.get("class"), "form-control")
        self.assertEqual(form.fields["code"].widget.attrs.get("class"), "form-control")

    def test_registration_rejects_wrong_invite_code(self):
        email = "wrong-invite@qq.com"
        code = self.request_code(email, "register")
        response = self.client.post(
            reverse("register"),
            {
                "display_name": "错误邀请码",
                "invite_code": "wrong-code",
                "email": email,
                "code": code,
                "password1": "secure-register-2026",
                "password2": "secure-register-2026",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("invite_code", response.context["form"].errors)
        self.assertFalse(User.objects.filter(email=email).exists())

    def test_registration_requires_employee_invitation(self):
        email = "no-invite@qq.com"
        code = self.request_code(email, "register")
        response = self.client.post(
            reverse("register"),
            {
                "display_name": "没有邀请码",
                "invite_code": "",
                "email": email,
                "code": code,
                "password1": "secure-register-2026",
                "password2": "secure-register-2026",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("invite_code", response.context["form"].errors)

    def test_existing_user_can_bind_email_in_account(self):
        user = User.objects.create_user(
            username="bind-user", password="bind-password", display_name="绑定成员"
        )
        self.client.force_login(user)
        email = "bind-user@qq.com"
        code = self.request_code(email, "bind")
        self.assertIn("绑定邮箱", mail.outbox[-1].body)
        response = self.client.post(
            reverse("bind_email"), {"email": email, "code": code}
        )
        self.assertRedirects(response, reverse("account"))
        user.refresh_from_db()
        self.assertEqual(user.email, email)
        self.assertEqual(user.username, "bind-user")
        self.client.logout()
        self.assertTrue(self.client.login(username=email, password="bind-password"))

