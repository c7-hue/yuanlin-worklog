import io
import json
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from datetime import timedelta

from .models import DailyReport, ShoppingItem, User, WeeklyDraft, WeeklyReport
from .assistant import should_include_team, team_context


@override_settings(
    KIMI_API_KEY="test-key",
    KIMI_BASE_URL="https://api.kimi.test/v1",
    KIMI_MODEL="test-model",
)
class AssistantTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            username="assistant-user", password="test-password", display_name="测试成员"
        )
        cls.url = reverse("assistant_chat")

    def setUp(self):
        self.client.force_login(self.user)

    def test_requires_login(self):
        self.client.logout()
        response = self.client.post(self.url, {})
        self.assertEqual(response.status_code, 302)

    @override_settings(KIMI_API_KEY="")
    def test_missing_configuration_returns_clear_error(self):
        response = self.client.post(
            self.url, {"message": "你好"}, content_type="application/json"
        )
        self.assertEqual(response.status_code, 503)

    def test_empty_message_is_rejected(self):
        response = self.client.post(
            self.url, {"message": " "}, content_type="application/json"
        )
        self.assertEqual(response.status_code, 400)

    @patch("reports.assistant.urlopen")
    def test_chat_uses_backend_credentials_and_returns_reply(self, mocked_urlopen):
        mocked_urlopen.return_value = io.BytesIO(
            json.dumps(
                {"choices": [{"message": {"content": "你好，我是远聆。"}}]}
            ).encode("utf-8")
        )

        response = self.client.post(
            self.url,
            {"message": "你好", "history": []},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["reply"], "你好，我是远聆。")
        api_request = mocked_urlopen.call_args.args[0]
        self.assertEqual(
            api_request.full_url, "https://api.kimi.test/v1/chat/completions"
        )
        self.assertEqual(api_request.get_header("Authorization"), "Bearer test-key")
        payload = json.loads(api_request.data.decode("utf-8"))
        self.assertEqual(payload["model"], "test-model")
        self.assertEqual(payload["messages"][-1]["content"], "你好")

    @patch("reports.assistant.urlopen")
    def test_api_failure_returns_friendly_error(self, mocked_urlopen):
        mocked_urlopen.side_effect = TimeoutError("timeout")
        response = self.client.post(
            self.url, {"message": "你好"}, content_type="application/json"
        )
        self.assertEqual(response.status_code, 502)
        self.assertIn("暂时无法连接", response.json()["message"])

    @patch("reports.assistant.urlopen")
    def test_named_member_question_includes_that_members_data(self, mocked_urlopen):
        mocked_urlopen.return_value = io.BytesIO(
            json.dumps({"choices": [{"message": {"content": "已查到"}}]}).encode()
        )
        boss = User.objects.create_user("zhangjianrong", display_name="张建荣")
        today = timezone.localdate()
        DailyReport.objects.create(
            user=boss,
            report_date=today,
            planned_work="张总今天完成的工作",
            tomorrow_plan="明天的安排",
        )

        response = self.client.post(
            self.url,
            {"message": "张总今天做了什么", "history": []},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        payload = json.loads(mocked_urlopen.call_args.args[0].data.decode())
        contexts = "\n".join(
            item["content"]
            for item in payload["messages"]
            if item["role"] == "system"
        )
        self.assertIn("张总今天完成的工作", contexts)
        self.assertIn("团队日报", contexts)


class AssistantReadDataTests(TestCase):
    def test_team_context_only_includes_published_data(self):
        user = User.objects.create_user("published-user")
        DailyReport.objects.create(
            user=user,
            report_date=timezone.localdate(),
            planned_work="已发布团队日报",
            tomorrow_plan="下一步",
        )
        WeeklyDraft.objects.create(
            user=user,
            week_start="2026-12-28",
            payload={"review2": "私人草稿内容"},
        )
        ShoppingItem.objects.create(name="团队待购物品", created_by=user)
        context = team_context()
        self.assertIn("已发布团队日报", context)
        self.assertIn("团队待购物品", context)
        self.assertNotIn("私人草稿内容", context)

    def test_team_data_is_only_loaded_for_team_questions(self):
        self.assertTrue(should_include_team("请汇总团队本周工作"))
        self.assertFalse(should_include_team("帮我写一份自己的日报"))

    def test_title_question_reads_today_plan_without_inventing_daily(self):
        boss = User.objects.create_user("boss", display_name="张建荣")
        today = timezone.localdate()
        weekly = WeeklyReport.objects.create(
            user=boss, week_start=today - timedelta(days=today.weekday())
        )
        weekly.day_plans.create(
            weekday=today.weekday(),
            planned_work="细化原型图并核对 PCB 尺寸",
            expected_result="原型图和尺寸清单",
        )

        message = "张总今天做了什么"
        context = team_context(message)

        self.assertTrue(should_include_team(message))
        self.assertIn("今天尚未提交日报", context)
        self.assertIn("细化原型图并核对 PCB 尺寸", context)
        self.assertIn("计划，不代表已完成", context)
        self.assertIn("原型图和尺寸清单", context)
