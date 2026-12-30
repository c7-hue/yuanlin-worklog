from datetime import date, timedelta
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from .forms import ShoppingItemForm
from .models import DailyReport, EmployeeInvitation, User, WeeklyDraft, WeeklyReport
from .purchases import validated_detail
from .workspace import WorkspaceError, clean


class PurchaseBoundaries(SimpleTestCase):
    def setUp(self):
        self.line = {"item": "模组", "price": 1, "qty": 1}
        self.payload = {
            "items": [self.line], "category": "硬件物料", "purpose": "联调",
            "reason": "新样机", "due": timezone.localdate().isoformat(),
        }

    def test_item_count_and_amount_limits(self):
        for count in (0, 1, 30, 31):
            with self.subTest(count=count):
                payload = self.payload | {"items": [self.line] * count}
                if 1 <= count <= 30:
                    self.assertEqual(validated_detail(payload)[1], count)
                else:
                    with self.assertRaises(ValueError):
                        validated_detail(payload)
        for key, limit in (("qty", 99999), ("price", 999999999)):
            for value in (0, 1, limit, limit + 1, 1.5, True):
                with self.subTest(key=key, value=value):
                    payload = self.payload | {"items": [self.line | {key: value}]}
                    if type(value) is int and 1 <= value <= limit:
                        self.assertEqual(validated_detail(payload)[1], value)
                    else:
                        with self.assertRaises(ValueError):
                            validated_detail(payload)

    def test_exact_total_and_one_cent_over(self):
        line = self.line | {"qty": 100, "price": 999999999}
        payload = self.payload | {"items": [line, self.line | {"price": 99}]}
        self.assertEqual(validated_detail(payload)[1], 99999999999)
        payload["items"][1]["price"] += 1
        with self.assertRaises(ValueError):
            validated_detail(payload)

    def test_dates_across_leap_day_and_invalid_dates(self):
        with patch("reports.purchases.timezone.localdate", return_value=date(2028, 3, 3)):
            for due in ("2028-02-29", "2028-03-03", "2028-03-04"):
                self.assertEqual(validated_detail(self.payload | {"due": due})[0]["due"], due)
            for due in ("2028-02-28", "2028-02-30", ""):
                with self.subTest(due=due), self.assertRaises(ValueError):
                    validated_detail(self.payload | {"due": due})

    def test_required_text_and_lengths(self):
        for key, limit in (("purpose", 1000), ("reason", 1000), ("category", 30), ("vendor", 200)):
            with self.subTest(key=key):
                value = "采" * limit
                self.assertEqual(validated_detail(self.payload | {key: value})[0][key], value)
                with self.assertRaises(ValueError):
                    validated_detail(self.payload | {key: value + "购"})
                if key != "vendor":
                    with self.assertRaises(ValueError):
                        validated_detail(self.payload | {key: "  "})

    def test_shopping_price_precision_and_blank(self):
        data = {"name": "测试件", "quantity": 3, "category": "其他"}
        for price, expected in (("", 0), ("0", 0), ("0.01", 3), ("0.29", 87), ("9999999999.99", 2999999999997)):
            with self.subTest(price=price):
                form = ShoppingItemForm(data | {"estimated_price": price})
                self.assertTrue(form.is_valid(), form.errors)
                self.assertEqual(form.save(commit=False).subtotal_cents, expected)
        for price in ("-0.01", "1.005", "10000000000.00"):
            with self.subTest(price=price):
                self.assertFalse(ShoppingItemForm(data | {"estimated_price": price}).is_valid())


class WeeklyBoundaries(SimpleTestCase):
    def test_work_week_across_new_year_and_field_limit(self):
        monday = date(2026, 12, 28)
        for length in (4999, 5000):
            data = clean({"plan0": "工" * length}, monday, "plan")
            self.assertEqual(data["date"], "2027-01-01")
            self.assertEqual(len(data["plan0"]), length)
        for invalid in ({"plan0": "工" * 5001}, {"plan0": " "}, {"plan0": "计划", "state0": "5"}):
            with self.assertRaises(WorkspaceError):
                clean(invalid, monday, "plan")

    def test_future_week_allows_draft_but_not_review(self):
        monday = date(2027, 1, 4)
        with patch("reports.workspace.timezone.localdate", return_value=monday - timedelta(days=1)):
            self.assertEqual(clean({}, monday, "draft")["date"], "2027-01-08")
            with self.assertRaises(WorkspaceError):
                clean({"review0": "总结"}, monday, "review")


class WorkflowStateTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser("fixture-owner")
        self.client.force_login(self.user)

    def test_expiry_label_matches_invitation_validity(self):
        now = timezone.now()
        invitation = EmployeeInvitation.objects.create(code="test-only", invited_by=self.user)
        with patch("django.utils.timezone.now", return_value=now):
            for seconds, status in ((-1, "已过期"), (0, "有效"), (1, "有效")):
                invitation.expires_at = now + timedelta(seconds=seconds)
                invitation.save()
                with self.subTest(seconds=seconds):
                    page = self.client.get(reverse("invitations"))
                    self.assertContains(page, f">{status}</span>")

    def test_daily_prefill_and_old_draft_do_not_publish_a_week(self):
        today = timezone.localdate()
        week = today - timedelta(days=today.weekday() + 7)
        DailyReport.objects.create(user=self.user, report_date=week, planned_work="联调", tomorrow_plan="复测")
        url = reverse("weekly_workspace")
        self.assertFalse(self.client.get(url).json()["records"][str(week)]["planDone"])
        WeeklyDraft.objects.create(user=self.user, week_start=week, payload={"plan0": "联调", "planDone": True})
        snapshot = self.client.get(url).json()
        self.assertFalse(snapshot["records"][str(week)]["planDone"])
        self.assertFalse(WeeklyReport.objects.exists())
        payload = {"action": "plan", "data": {"plan0": "联调"}, "week": str(week),
                   "version": snapshot["versions"][str(week)]}
        self.assertTrue(self.client.post(url, payload, content_type="application/json").json()["planDone"])
        self.assertTrue(self.client.get(url).json()["records"][str(week)]["planDone"])
