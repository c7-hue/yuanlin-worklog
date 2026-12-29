from django.test import TestCase
from django.urls import reverse

from .models import EmployeeInvitation, User


class InvitationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_superuser("invite-owner")
        cls.employee = User.objects.create_user("ordinary-user")

    def test_owner_can_create_and_revoke_invitation(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("invitations"), {"email": "new-user@qq.com", "note": "新员工"}
        )
        self.assertRedirects(response, reverse("invitations"))
        invitation = EmployeeInvitation.objects.get(email="new-user@qq.com")
        self.assertTrue(invitation.code)
        self.assertTrue(invitation.is_valid())
        self.client.post(reverse("invitation_revoke", args=[invitation.pk]))
        invitation.refresh_from_db()
        self.assertFalse(invitation.is_active)

    def test_ordinary_user_cannot_manage_invitations(self):
        self.client.force_login(self.employee)
        self.assertEqual(self.client.get(reverse("invitations")).status_code, 403)

    def test_new_user_can_login_with_invitation_code_once(self):
        invitation = EmployeeInvitation.objects.create(
            email="invite-login@qq.com",
            code="single-use-code",
            invited_by=self.owner,
        )
        response = self.client.post(
            reverse("invitation_login"),
            {"email": "invite-login@qq.com", "code": "single-use-code"},
        )
        self.assertRedirects(response, reverse("account"))
        user = User.objects.get(email="invite-login@qq.com")
        self.assertEqual(user.username, "invite-login@qq.com")
        invitation.refresh_from_db()
        self.assertIsNotNone(invitation.used_at)
        self.client.logout()
        response = self.client.post(
            reverse("invitation_login"),
            {"email": "invite-login@qq.com", "code": "single-use-code"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("code", response.context["form"].errors)

