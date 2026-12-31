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

    def test_cancel_is_owner_only_idempotent_and_prevents_worker_claim(self):
        owner, _ = self.student("queue_owner")
        self.pair_runner(owner)
        other, _ = self.student("queue_other")
        job = self.request(owner, "POST", "/runs", status=202,
                           data={"async": True, "problem_version_id": "E1002", "files": {"a.py": "pass"}})
        path = "/jobs/" + job["id"]
        self.request(other, "POST", path + "/cancel", status=403)
        for _ in range(2):
            self.assertEqual(self.request(owner, "POST", path + "/cancel")["status"], "cancelled")
        with self.app.app_context():
            self.assertFalse(evaluation.work_once(job["id"]))
        self.assertEqual(self.request(owner, "GET", path)["status"], "cancelled")

    def test_monitoring_summary_groups_practice_jobs_without_disclosing_them_to_teachers(self):
        owner, _ = self.student("queue_summary")
        self.pair_runner(owner)
        self.request(owner, "POST", "/runs", status=202,
                     data={"async": True, "problem_version_id": "E1002", "files": {"a.py": "pass"}})
        path = "/admin/monitoring/summary"
        self.request(self.teacher, "GET", path, status=403)
        self.assertEqual(self.request(self.admin, "GET", path)["counts"], {"queued": 1})
        self.assertEqual(self.request(self.teacher, "GET", "/admin/tasks")["total"], 0)
