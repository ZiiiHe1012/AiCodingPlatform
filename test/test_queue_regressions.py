from unittest.mock import patch

from backend import evaluation, model_client
from backend.core import db
from backend.sandbox import ServiceFault, TransientServiceFault
from test.support import ApiTestCase


class QueueRegressionTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.admin = self.login_builtin("builtin-admin")

    def configure(self, limit):
        self.request(self.admin, "PUT", "/settings/ai", data={
            "url": "https://model.invalid/chat", "name": "test-model", "daily_call_limit": limit,
        })

    def test_reconfiguring_daily_limit_keeps_spent_calls(self):
        self.configure(1)
        with self.app.app_context():
            model_client._reserve_daily_call()
            with self.assertRaisesRegex(ServiceFault, "额度已用完"):
                model_client._reserve_daily_call()
        self.configure(2)
        with self.app.app_context():
            model_client._reserve_daily_call()
            with self.assertRaisesRegex(ServiceFault, "额度已用完"):
                model_client._reserve_daily_call()

    def test_timeout_refusal_and_transport_errors_have_distinct_messages(self):
        self.configure(5)
        with self.app.app_context(), patch.object(model_client, "_connection") as connect:
            for fault, text in ((TimeoutError, "超时"), (ConnectionRefusedError, "拒绝连接"), (OSError, "无法连接")):
                with self.subTest(fault=fault):
                    connect.reset_mock()
                    connect.return_value.request.side_effect = fault
                    with self.assertRaisesRegex(TransientServiceFault, text):
                        model_client.chat([{"role": "user", "content": "test"}], 32)
                    connect.return_value.close.assert_called()
