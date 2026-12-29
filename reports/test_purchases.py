from datetime import timedelta

from django.contrib.auth.models import Group
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import PurchaseRequest, User


class PurchaseTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_superuser("boss", password=None)
        cls.employee = User.objects.create_user("buyer")
        cls.manager = User.objects.create_user("manager")
        cls.manager.groups.add(Group.objects.get(name="汇报管理员"))
        cls.url = reverse("purchase_api")
        cls.payload = {
            "action": "submit", "due": str(timezone.localdate()),
            "items": [{"item": "模组", "price": 12800, "qty": 10},
                      {"item": "排线", "price": 1250, "qty": 10}],
            "category": "硬件物料", "purpose": "组装样机", "reason": "验证信号",
            "cents": 1, "applicant": cls.owner.pk, "status": "approved",
        }

    def post(self, user, payload):
        self.client.force_login(user)
        return self.client.post(self.url, payload, content_type="application/json")

    def create_request(self):
        response = self.post(self.employee, self.payload)
        self.assertEqual(response.status_code, 201)
        return response.json()["id"]

    def test_auth_and_csrf(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)
        c = Client(enforce_csrf_checks=True)
        c.force_login(self.employee)
        page = c.get(reverse("center"))
        self.assertContains(page, 'data-page="budget"')
        self.assertContains(page, self.url)
        self.assertContains(page, "budget.js")
        self.assertEqual(c.post(self.url, self.payload, content_type="application/json").status_code, 403)
        result = c.post(self.url, self.payload, content_type="application/json",
                        HTTP_X_CSRFTOKEN=c.cookies["csrftoken"].value)
        self.assertEqual(result.status_code, 201)

    def test_total_and_owner_computed_on_server(self):
        self.create_request()
        obj = PurchaseRequest.objects.get()
        self.assertEqual(obj.cents, 140500)
        self.assertEqual(obj.status, "pending")
        self.assertEqual(obj.applicant, self.employee)
        self.assertIsNone(obj.reviewer)

    def test_report_manager_has_no_purchase_privileges(self):
        key = self.create_request()
        for actor in (self.employee, self.manager):
            self.assertEqual(self.post(actor, {"action": "approved", "id": key}).status_code, 403)
        self.assertEqual(len(self.client.get(self.url).json()), 1)
        self.client.force_login(self.owner)
        self.assertEqual(len(self.client.get(self.url).json()), 1)

    def test_validation(self):
        for change in ({"items": []}, {"items": [None]}, {"due": "2020-01-01"},
                       {"purpose": " "}, {"reason": ""}, {"items": self.payload["items"]*16},
                       {"items": [{"item": "线", "qty": True, "price": 1}]},
                       {"items": [{"item": "线", "qty": 2, "price": -1}]}):
            with self.subTest(change=change):
                self.assertEqual(self.post(self.employee, self.payload | change).status_code, 400)
        self.assertFalse(PurchaseRequest.objects.exists())

    def test_approve_once_and_show_employee_decision(self):
        key = self.create_request()
        self.assertEqual(self.post(self.owner, {"action": "approved", "id": key}).status_code, 200)
        self.assertEqual(self.post(self.owner, {"action": "rejected", "id": key, "note":"test"}).status_code, 409)
        self.client.force_login(self.employee)
        record = self.client.get(self.url).json()[0]
        self.assertEqual(record["status"], "approved")
        self.assertEqual(record["reviewerName"], self.owner.name)
        self.assertTrue(record["reviewed"])

    def test_return_reject_and_reapply(self):
        for state in ("returned", "rejected"):
            decision = {"id": self.create_request(), "action": state}
            self.assertEqual(self.post(self.owner, decision).status_code, 400)
            self.assertEqual(self.post(self.owner, decision | {"note": "需报价"}).status_code, 200)
        self.assertEqual(PurchaseRequest.objects.filter(note="需报价").count(), 2)

    def test_no_self_approval_after_promotion(self):
        self.assertEqual(self.post(self.owner, self.payload).status_code, 403)
        key = self.create_request()
        self.employee.is_staff = self.employee.is_superuser = True
        self.employee.save()
        self.assertEqual(self.post(self.employee, {"id": key, "action": "approved"}).status_code, 409)

    def update_payload(self, key, **overrides):
        return self.payload | {
            "action": "update", "id": key,
            "items": [{"item": "修改后的物品", "price": 2000, "qty": 3}],
            **overrides,
        }

    def test_pending_request_can_be_seen_and_edited_by_all_employees(self):
        key = self.create_request()
        other = User.objects.create_user("other-editor")
        response = self.post(other, self.update_payload(key))
        self.assertEqual(response.status_code, 200)
        record = PurchaseRequest.objects.get(pk=key)
        self.assertEqual(record.cents, 6000)
        self.assertEqual(record.status, "pending")
        self.assertEqual(len(self.client.get(self.url).json()), 1)

    def test_processed_request_can_be_resubmitted_by_applicant(self):
        key = self.create_request()
        self.assertEqual(self.post(self.owner, {"action": "approved", "id": key}).status_code, 200)
        response = self.post(self.employee, self.update_payload(key))
        self.assertEqual(response.status_code, 200)
        record = PurchaseRequest.objects.get(pk=key)
        self.assertEqual(record.status, "pending")
        self.assertIsNone(record.reviewer)
        self.assertIsNone(record.reviewed)
        self.assertEqual(record.note, "")
        self.assertEqual(record.cents, 6000)

    def test_processed_request_cannot_be_resubmitted_by_other_employee(self):
        key = self.create_request()
        self.assertEqual(self.post(self.owner, {"action": "approved", "id": key}).status_code, 200)
        other = User.objects.create_user("not-applicant")
        self.assertEqual(self.post(other, self.update_payload(key)).status_code, 403)

    def test_today_and_previous_three_days_are_allowed(self):
        self.payload["due"] = str(timezone.localdate() - timedelta(days=3))
        self.assertEqual(self.post(self.employee, self.payload).status_code, 201)
        self.payload["due"] = str(timezone.localdate() - timedelta(days=4))
        self.assertEqual(self.post(self.employee, self.payload).status_code, 400)
