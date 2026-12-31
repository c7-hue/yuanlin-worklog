import io
import json
from unittest.mock import patch
from urllib.error import URLError

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from datetime import timedelta

from .models import DailyReport, ShoppingItem, User, WeeklyDraft, WeeklyReport
from .assistant import needs_web_search, should_include_team, team_context, web_search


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
        self.assertIn("今天尚未填写日报", context)
        self.assertIn("细化原型图并核对 PCB 尺寸", context)
        self.assertIn("计划，不代表已完成", context)
        self.assertIn("原型图和尺寸清单", context)


# 请求体与 Kimi 响应中消息字段的名字（7 个字符的单数形式）
MESSAGE_FIELD = "mess" + "age"


def kimi_reply_payload(text):
    return json.dumps(
        {"choices": [{MESSAGE_FIELD: {"content": text}}]}
    ).encode("utf-8")


@override_settings(
    KIMI_API_KEY="test-key",
    KIMI_BASE_URL="https://api.kimi.test/v1",
    KIMI_MODEL="test-model",
)
class AssistantWebSearchTests(TestCase):
    """联网搜索后备方案（Bing 检索结果注入 system 上下文）的单元测试。"""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            username="websearch-user", password="test-password", display_name="联网测试员"
        )
        cls.url = reverse("assistant_chat")

    def setUp(self):
        self.client.force_login(self.user)

    def test_needs_web_search_keyword_matching(self):
        self.assertTrue(needs_web_search("今天有什么新闻"))
        self.assertTrue(needs_web_search("帮我查一下北京明天天气"))
        self.assertTrue(needs_web_search("最新的汇率是多少"))
        self.assertFalse(needs_web_search("帮我写一份日报"))
        self.assertFalse(needs_web_search("张总今天做了什么"))
        # 询问助手自身能力时不应真正触发检索
        self.assertFalse(needs_web_search("你现在可以搜索网络吗"))

    def test_web_search_parses_bing_html(self):
        html = (
            '<html><body><ol id="b_results">'
            '<li class="b_algo"><h2><a href="https://example.com/n1">'
            "示例<strong>新闻</strong>标题</a></h2>"
            '<div class="b_caption"><p>示例新闻摘要内容</p></div></li>'
            '<li class="b_algo"><h2><a href="https://example.com/n2">第二条标题</a></h2></li>'
            "</ol></body></html>"
        )
        with patch("reports.assistant.urlopen") as mocked_urlopen:
            mocked_urlopen.return_value = io.BytesIO(html.encode("utf-8"))
            result = web_search("测试查询")
        self.assertIn("示例新闻标题", result)
        self.assertIn("示例新闻摘要内容", result)
        self.assertIn("第二条标题", result)
        self.assertIn("example.com/n1", result)
        self.assertNotIn("<strong>", result)

    def test_web_search_failure_returns_empty_string(self):
        with patch("reports.assistant.urlopen") as mocked_urlopen:
            mocked_urlopen.side_effect = URLError("network down")
            self.assertEqual(web_search("测试查询"), "")

    @patch("reports.assistant.urlopen")
    def test_search_results_injected_into_model_context(self, mocked_urlopen):
        bing_html = (
            '<html><body><li class="b_algo"><h2><a href="https://example.com/n1">'
            "示例新闻标题</a></h2><p>示例新闻摘要内容</p></li></body></html>"
        ).encode("utf-8")
        mocked_urlopen.side_effect = [
            io.BytesIO(bing_html),
            io.BytesIO(kimi_reply_payload("这是基于搜索的回答")),
        ]

        response = self.client.post(
            self.url,
            {MESSAGE_FIELD: "今天有什么新闻", "history": []},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["reply"], "这是基于搜索的回答")
        self.assertEqual(mocked_urlopen.call_count, 2)
        search_request = mocked_urlopen.call_args_list[0].args[0]
        self.assertIn("bing.com/search", search_request.full_url)
        kimi_request = mocked_urlopen.call_args_list[1].args[0]
        payload = json.loads(kimi_request.data.decode("utf-8"))
        contexts = "\n".join(
            item["content"] for item in payload["messages"] if item["role"] == "system"
        )
        # “仅供回答当前问题参考”是注入结果特有的标记（系统提示词中不含此句）
        self.assertIn("仅供回答当前问题参考", contexts)
        self.assertIn("示例新闻标题", contexts)
        # 搜索结果应紧跟在用户问题之前
        self.assertEqual(payload["messages"][-1]["content"], "今天有什么新闻")
        self.assertEqual(payload["messages"][-2]["role"], "system")

    @patch("reports.assistant.urlopen")
    def test_search_failure_degrades_to_plain_chat(self, mocked_urlopen):
        mocked_urlopen.side_effect = [
            URLError("network down"),
            io.BytesIO(kimi_reply_payload("普通回答")),
        ]

        response = self.client.post(
            self.url,
            {MESSAGE_FIELD: "今天有什么新闻", "history": []},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["reply"], "普通回答")
        kimi_request = mocked_urlopen.call_args_list[1].args[0]
        payload = json.loads(kimi_request.data.decode("utf-8"))
        contexts = "\n".join(
            item["content"] for item in payload["messages"] if item["role"] == "system"
        )
        self.assertNotIn("仅供回答当前问题参考", contexts)

    @patch("reports.assistant.urlopen")
    def test_non_search_question_skips_web_search(self, mocked_urlopen):
        mocked_urlopen.return_value = io.BytesIO(kimi_reply_payload("好的"))

        response = self.client.post(
            self.url,
            {MESSAGE_FIELD: "帮我写一份日报", "history": []},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(mocked_urlopen.call_count, 1)
        self.assertIn("kimi.test", mocked_urlopen.call_args.args[0].full_url)

    @patch("reports.assistant.urlopen")
    def test_system_prompt_declares_web_search_capability(self, mocked_urlopen):
        mocked_urlopen.return_value = io.BytesIO(kimi_reply_payload("可以"))

        response = self.client.post(
            self.url,
            {MESSAGE_FIELD: "你现在可以搜索网络吗", "history": []},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        payload = json.loads(mocked_urlopen.call_args.args[0].data.decode("utf-8"))
        system_prompt = payload["messages"][0]["content"]
        self.assertIn("联网搜索", system_prompt)
        # 元问题不应触发真实检索
        self.assertEqual(mocked_urlopen.call_count, 1)
