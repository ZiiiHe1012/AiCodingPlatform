from unittest.mock import patch

from backend import evaluation, model_client
from backend.core import db
from backend.sandbox import ServiceFault, TransientServiceFault
from test.support import ApiTestCase


class QueueRegressionTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.admin = self.login_builtin("builtin-admin")

    def test_idle_worker_and_usage_do_not_request_a_write_lock(self):
        owner, user = self.student("idle_queue")
        with self.app.app_context():
            db().execute("""INSERT INTO evaluation_model_steps(job_id,step,user_id,scope,fingerprint,token,reserved)
                VALUES('expired',1,?,'practice-E1002','test','old',80)""", (user,))
            db().commit()
            db().execute("PRAGMA query_only=ON")
            self.assertFalse(evaluation.work_once())
            usage = self.request(owner, "GET", "/ai/usage?scope=practice-E1002")
            self.assertEqual((usage["reserved_requests"], usage["reserved_tokens"]), (0, 0))

    def test_takeover_keeps_one_request_but_releases_expired_tokens(self):
        owner, user = self.student("quota_takeover")
        with self.app.app_context():
            conn = db()
            jid = evaluation._create("ai", user, None, "E1002", {})
            conn.commit()
            _, token = evaluation._claim(jid)
            conn.executemany("""INSERT INTO evaluation_model_steps
                (job_id,step,user_id,scope,fingerprint,token,reserved,actual)
                VALUES(?,?,?,'practice-E1002','test',?,?,?)""",
                [(jid, 0, user, token, 0, 12), (jid, 1, user, token, 80, None)])
            conn.commit()

            def reserved():
                usage = self.request(owner, "GET", "/ai/usage?scope=practice-E1002")
                return usage["reserved_requests"], usage["reserved_tokens"]

            self.assertEqual(reserved(), (1, 80))
            conn.execute("UPDATE evaluation_jobs SET lease=0 WHERE id=?", (jid,))
            conn.commit()
            self.assertEqual(reserved(), (1, 0))
            evaluation._claim(jid)
            self.assertEqual(reserved(), (1, 0))

    def test_interactive_work_gets_a_turn_without_starving_grades(self):
        _, user = self.student("queue_fairness")
        with self.app.app_context():
            for kind in ["grade"] * 6 + ["full_check", "ai"] * 4:
                evaluation._create(kind, user, None, "E1015", {})
            db().execute("UPDATE evaluation_jobs SET created='2000' WHERE kind='grade'")
            db().commit()
            first = [evaluation._claim(None)[0]["kind"] for _ in range(4)]
            self.assertNotEqual(first[0], "grade")
            self.assertIn("grade", first)

    def test_old_jobs_are_claimed_but_compact_retries_stay_on_new_workers(self):
        student, user = self.student("upgrade_jobs")
        result = self.request(student, "POST", "/submissions", status=202, headers={"Idempotency-Key": "upgrade"},
                              data={"problem_version_id": "E1001", "files": {"attempt.py": "pass"}})
        with self.app.app_context():
            conn = db()
            legacy = evaluation._create("grade", user, None, "E1001", {})
            conn.execute("UPDATE evaluation_jobs SET state='grade_v2_queued',created='2000' WHERE id=?", (legacy,))
            conn.execute("UPDATE evaluation_jobs SET state='grade_v2_queued' WHERE submission_id=?", (result["id"],))
            conn.commit()
            self.assertEqual(evaluation._claim(None)[0]["id"], legacy)
            self.assertEqual(evaluation._claim(None)[0]["state"], evaluation.GRADE_QUEUED)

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

    def test_assistant_uses_browser_result_and_never_dispatches_to_the_local_terminal(self):
        self.configure(5)
        owner, _ = self.student("browser_assistant")
        job = self.request(owner, "POST", "/ai/messages", status=202, data={
            "async": True, "browser": True, "problem_version_id": "E1002", "active_file": "answer.py",
            "files": {"answer.py": "pass"}, "message": "运行公开测试并解释",
        })
        replies = [({"action": "test"}, 3), ({"action": "finish", "text": "请检查失败用例。"}, 4)]
        outcome = {"code": 1, "output": "browser-case-7 failed", "timed_out": False}
        with self.app.app_context(), patch.object(model_client, "chat", side_effect=replies) as chat, \
                patch("backend.local_runner.dispatch", return_value=outcome) as dispatch, \
                patch.object(evaluation, "_terminal") as terminal:
            self.assertTrue(evaluation.work_once(job["id"]))
        self.assertEqual(dispatch.call_args.kwargs["browser_job"], job["id"])
        self.assertIn("browser-case-7 failed", chat.call_args.args[0][-1]["content"])
        terminal.assert_not_called()
        self.assertEqual(self.request(owner, "GET", "/jobs/" + job["id"])["status"], "done")

    def test_full_check_queue_age_buckets_exclude_cancelled_tasks(self):
        owner, _ = self.student("full_check_queue")
        job = self.request(owner, "POST", "/runs/full-check", status=202,
                           data={"async": True, "problem_version_id": "E1015", "files": {"a.py": "pass"}})
        with self.app.app_context():
            db().execute("UPDATE evaluation_jobs SET updated='2001-01-01' WHERE id=?", (job["id"],))
            db().commit()
        for expected in (1, 0):
            summary = self.request(self.admin, "GET", "/admin/tasks")
            self.assertEqual(summary["queued_by_kind"]["full_check"], expected)
            self.assertEqual((summary["queued_over_60"], summary["queued_over_180"]), (expected, expected))
            if expected:
                self.request(owner, "POST", "/jobs/" + job["id"] + "/cancel")

    def test_interrupted_model_output_only_recovers_a_complete_read(self):
        read = '{"action":"read","file":"a.py"}'
        edit = '{"action":"edit","file":"a.py","before":"a","after":"b"}'
        suffix = '{"action":"finish","text":"done"}'
        self.assertEqual(model_client.parse_answer(read + '{"action":', truncated=True)["file"], "a.py")
        self.assertEqual(model_client.parse_answer(edit + suffix)["action"], "edit")
        for interrupted in (edit, suffix, edit + suffix):
            with self.subTest(interrupted=interrupted), self.assertRaises(ValueError):
                model_client.parse_answer(interrupted, truncated=True)
