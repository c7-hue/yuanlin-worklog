import io
import json
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

from .models import User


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
                {"choices": [{"message": {"content": "你好，我是小聆。"}}]}
            ).encode("utf-8")
        )

        response = self.client.post(
            self.url,
            {"message": "你好", "history": []},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["reply"], "你好，我是小聆。")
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

