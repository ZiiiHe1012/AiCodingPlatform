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
