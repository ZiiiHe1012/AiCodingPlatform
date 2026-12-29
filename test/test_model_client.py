import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from flask import Flask

from backend import ai_settings, capacity, model_client
from backend.core import db
from backend.sandbox import ServiceFault, TransientServiceFault


class ModelClientTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        app = Flask(__name__)
        app.config["DATABASE"] = str(Path(directory.name) / "model.sqlite3")
        capacity.configure(app, model_slots=1)
        self.enterContext(app.app_context())
        conn = db()
        self.addCleanup(conn.close)
        ai_settings.init_db(conn)
        conn.execute("INSERT INTO ai_service_settings VALUES (1, ?, ?, ?)",
                     ("https://model.invalid/chat?v=2", "class-model", "test-key"))
        conn.execute("INSERT INTO model_daily_policy VALUES (1, 2)")
        conn.commit()
        self.connection = self.enterContext(patch.object(model_client, "_connection")).return_value
        self.response = self.connection.getresponse.return_value
        self.response.status = 200
        self.answer = {"action": "finish", "text": "已完成"}
        self.reply(json.dumps(self.answer))

    def reply(self, content, tokens=42):
        self.response.read.return_value = json.dumps({
            "choices": [{"message": {"content": content}}],
            "usage": {"total_tokens": tokens},
        }).encode()

    def test_success_preserves_request_key_and_returns_parsed_usage(self):
        messages = [{"role": "user", "content": "检查文件"}]
        answer, tokens = model_client.chat(messages, 512, request_key="step-1")
        self.assertEqual((answer, tokens), (self.answer, 42))
        args, kwargs = self.connection.request.call_args
        self.assertEqual(args, ("POST", "/chat?v=2"))
        self.assertEqual(kwargs["headers"]["Idempotency-Key"], "step-1")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer test-key")
        self.assertEqual(json.loads(kwargs["body"]), {
            "model": "class-model", "messages": messages, "max_tokens": 512, "temperature": 0,
        })
        self.assertEqual(ai_settings.public_options()["daily_calls_used"], 1)
        self.connection.close.assert_called()

    def test_bad_reply_and_timeout_count_toward_the_same_daily_limit(self):
        self.reply("incomplete")
        with self.assertRaises(model_client.InvalidModelResponse) as caught:
            model_client.chat([], 128)
        self.assertEqual(caught.exception.usage, 42)
        self.connection.getresponse.side_effect = TimeoutError()
        with self.assertRaises(TransientServiceFault):
            model_client.chat([], 128)
        status = ai_settings.public_options()
        self.assertEqual(status["daily_calls_used"], 2)
        self.assertFalse(status["available"])
        with self.assertRaisesRegex(ServiceFault, "额度已用完"):
            model_client.chat([], 128)
        self.assertEqual(self.connection.request.call_count, 2)
        self.assertEqual(capacity.current_capacity()["model"]["available"], 1)

    def test_frozen_model_mismatch_and_paused_service_do_not_spend_quota(self):
        with self.assertRaisesRegex(ServiceFault, "冻结"):
            model_client.chat([], 128, model="previous-model")
        with db() as conn:
            conn.execute("UPDATE model_daily_policy SET maximum=0")
        self.assertFalse(ai_settings.public_options()["available"])
        with self.assertRaisesRegex(ServiceFault, "已暂停"):
            model_client.chat([], 128)
        self.connection.request.assert_not_called()
        self.assertEqual(ai_settings.public_options()["daily_calls_used"], 0)
        self.assertEqual(capacity.current_capacity()["model"]["in_use"], 0)

    def test_provider_errors_distinguish_retryable_and_billing_failures(self):
        with db() as conn:
            conn.execute("UPDATE model_daily_policy SET maximum=NULL")
        for status, retryable in ((402, False), (400, False), (408, True), (429, True), (503, True)):
            with self.subTest(status=status):
                self.response.status = status
                with self.assertRaisesRegex(ServiceFault, str(status)) as caught:
                    model_client.chat([], 128)
                self.assertEqual(isinstance(caught.exception, TransientServiceFault), retryable)
        self.response.read.assert_not_called()
        self.assertEqual(ai_settings.public_options()["daily_calls_used"], 5)

    def test_oversize_reply_is_rejected_and_invalid_token_count_is_ignored(self):
        self.response.read.return_value = b"x" * (256 * 1024 + 1)
        with self.assertRaisesRegex(ServiceFault, "大小限制"):
            model_client.chat([], 128)
        self.reply(json.dumps(self.answer), tokens=True)
        self.assertEqual(model_client.chat([], 128), (self.answer, None))
