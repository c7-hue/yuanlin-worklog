from django.test import TestCase
from django.urls import reverse

from .models import ShoppingItem, User


class ShoppingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.alice = User.objects.create_user("alice", password="password")
        cls.bob = User.objects.create_user("bob", password="password")

    def setUp(self):
        self.client.force_login(self.alice)
        self.pending = reverse("center") + "?shopping=pending#budget"
        self.summary = reverse("shopping_summary") + "?include=items"
        self.data = {
            "name": "测试传感器",
            "specification": "TEST-100",
            "category": "硬件物料",
            "quantity": 3,
            "estimated_price": "12.50",
            "expected_date": "2026-12-30",
            "notes": "用于联调",
        }

    def create_item(self):
        response = self.client.post(reverse("shopping_create"), self.data)
        self.assertRedirects(response, self.pending)
        return ShoppingItem.objects.get(name="测试传感器")

    def test_login_required(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("shopping_list")).status_code, 302)

    def test_old_list_bookmarks_open_the_budget_tab(self):
        for status in ("pending", "bought", "all", "unknown"):
            with self.subTest(status=status):
                expected = status if status != "unknown" else "pending"
                self.assertRedirects(
                    self.client.get(reverse("shopping_list"), {"status": status}),
                    reverse("center") + f"?shopping={expected}#budget",
                )
        self.assertRedirects(self.client.get(reverse("shopping_list")), self.pending)
        self.assertContains(self.client.get(reverse("shopping_create")), self.pending, count=2)
        self.assertNotContains(self.client.get(reverse("center")), 'href="/shopping/"')

    def test_create_and_all_members_can_edit(self):
        item = self.create_item()
        self.assertEqual(item.subtotal_cents, 3750)
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(self.summary).json()["items"][0]["name"], "测试传感器")
        data = self.data | {"quantity": 4, "estimated_price": "20.00"}
        response = self.client.post(reverse("shopping_edit", args=[item.pk]), data)
        self.assertRedirects(response, self.pending)
        item.refresh_from_db()
        self.assertEqual(item.quantity, 4)
        self.assertEqual(item.estimated_price_cents, 2000)
        self.assertEqual(item.subtotal_cents, 8000)
        self.assertEqual(item.created_by, self.alice)

    def test_mark_bought_and_restore(self):
        item = self.create_item()
        self.client.post(reverse("shopping_toggle", args=[item.pk]))
        item.refresh_from_db()
        self.assertEqual(item.status, ShoppingItem.Status.BOUGHT)
        self.assertIsNotNone(item.bought_at)
        response = self.client.get(self.summary + "&status=bought").json()
        self.assertEqual(response["pending_count"], 0)
        self.assertEqual(response["items"][0]["name"], "测试传感器")
        edit = response["items"][0]["edit_url"]
        self.assertRedirects(self.client.post(edit, self.data), reverse("center") + "?shopping=bought#budget")
        self.client.post(reverse("shopping_toggle", args=[item.pk]))
        item.refresh_from_db()
        self.assertEqual(item.status, ShoppingItem.Status.PENDING)
        self.assertIsNone(item.bought_at)

    def test_all_members_can_delete(self):
        item = self.create_item()
        self.client.force_login(self.bob)
        response = self.client.post(reverse("shopping_delete", args=[item.pk]))
        self.assertRedirects(response, self.pending)
        self.assertFalse(ShoppingItem.objects.filter(pk=item.pk).exists())

    def test_in_place_actions_and_counts(self):
        item = self.create_item()
        other = ShoppingItem.objects.create(name="另一项", created_by=self.bob)
        row = self.client.get(self.summary + "&status=all").json()["items"][1]
        self.assertEqual(row["notes"], self.data["notes"])
        self.assertEqual(row["unit_price"], 1250)
        headers = {"Accept": "application/json"}
        for status in ("bought", "bought", "pending"):
            response = self.client.post(row["toggle_url"], {"status": status}, headers=headers)
            self.assertEqual(response.json(), {"status": status})
            result = self.client.get(self.summary + "&status=all").json()
            self.assertEqual(result["pending_count"], 2 if status == "pending" else 1)
            self.assertEqual(len(result["items"]), 2)
        self.assertEqual(self.client.post(row["toggle_url"], {"status": "invalid"}).status_code, 400)
        self.assertEqual(self.client.post(row["delete_url"], headers=headers).json(), {"deleted": True})
        self.assertFalse(ShoppingItem.objects.filter(pk=item.pk).exists())
        self.assertTrue(ShoppingItem.objects.filter(pk=other.pk).exists())

    def test_quantity_must_be_positive(self):
        response = self.client.post(
            reverse("shopping_create"), self.data | {"quantity": 0}
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)

    def test_summary_returns_pending_count(self):
        self.create_item()
        response = self.client.get(reverse("shopping_summary"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"pending_count": 1})

    def test_budget_tab_only_lists_items_still_to_buy(self):
        item = self.create_item()
        ShoppingItem.objects.create(
            name="已买物品", created_by=self.bob, status=ShoppingItem.Status.BOUGHT
        )
        url = reverse("shopping_summary") + "?include=items"
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.bob)
        data = self.client.get(url).json()
        self.assertEqual(data["pending_count"], 1)
        self.assertEqual([row["name"] for row in data["items"]], [item.name])
        self.assertEqual(data["items"][0]["subtotal"], 3750)
        self.assertEqual(data["items"][0]["creator"], self.alice.name)
        self.assertEqual(data["items"][0]["edit_url"], reverse("shopping_edit", args=[item.pk]))
        self.client.post(reverse("shopping_toggle", args=[item.pk]))
        self.assertEqual(self.client.get(url).json(), {"pending_count": 0, "items": []})

