from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from backend import evaluation
from test.support import ApiTestCase


class PlatformApiTests(ApiTestCase):
    def test_command_and_project_check_return_plain_text(self):
        student, _ = self.student("terminal_student")
        colored = "\x1b[1m\x1b[46m RUN \x1b[49m\x1b[22m\n\x1b[32m✓\x1b[39m 中文 [2]"
        device, headers = self.pair_runner(student)
        for command, code in ((None, 0), ("npm test", 1)):
            with self.subTest(command=command):
                data = {"problem_version_id": "E1001", "files": {"notes.txt": "practice"}, "command": command}
                with ThreadPoolExecutor(max_workers=1) as pool:
                    reply = pool.submit(self.request, student, "POST", "/runs", data=data)
                    task = self.take_task(device, headers)
                    self.assertEqual(task["project"], data["files"])
                    self.request(device, "POST", "/local-runner/result", headers=headers, data={
                        "id": task["id"], "nonce": task["nonce"], "code": code, "output": colored, "timed_out": False,
                    })
                    run = reply.result(timeout=5)
                expected = f"退出码 {code}\n RUN \n✓ 中文 [2]"
                self.assertEqual(run["message"], expected)
                self.assertEqual(run["exit_code"], code)
                with self.app.app_context():
                    conn = evaluation.db()
                    conn.execute("UPDATE evaluation_jobs SET result=json_set(result,'$.message',?) WHERE id=?",
                                 (f"退出码 {code}\n{colored}", run["job_id"]))
                    conn.commit()
                saved = self.request(student, "GET", f"/jobs/{run['job_id']}")
                self.assertEqual(saved["result"]["message"], expected)

    def test_admin_can_requeue_a_failed_grade_only_once(self):
        student, _ = self.student("queue_student")
        admin = self.login_builtin("builtin-admin")
        submission = self.request(
            student, "POST", "/submissions", status=202,
            data={"problem_version_id": "E1001", "files": {"notes.txt": "practice"}},
            headers={"Idempotency-Key": "queue-test-submission"},
        )
        tasks = self.request(admin, "GET", "/admin/tasks")
        job, = tasks["items"]
        self.assertEqual(job["submission_id"], submission["id"])
        self.assertEqual(job["state"], "queued")

        with self.app.app_context(), patch.object(
            evaluation, "_grade", side_effect=evaluation.ServiceFault("评分服务暂不可用")
        ):
            self.assertTrue(evaluation.work_once(job["id"]))

        job_path = f"/jobs/{job['id']}"
        retry_path = f"/admin/tasks/{job['id']}/retry"
        submission_path = f"/submissions/{submission['id']}"
        reason = {"reason": "评分服务已恢复"}
        self.assertEqual(self.request(admin, "GET", job_path)["status"], "failed")
        self.assertEqual(self.request(student, "GET", submission_path)["status"], "SYSTEM_FAILED")
        self.request(student, "POST", retry_path, data=reason, status=403)
        self.request(admin, "POST", retry_path, data=reason)
        self.request(admin, "POST", retry_path, data=reason, status=409)

        job = self.request(admin, "GET", job_path)
        self.assertEqual(job["status"], "queued")
        self.assertEqual(self.request(student, "GET", submission_path)["status"], "QUEUED")
        retries = [event["detail"] for event in job["events"] if event["event"] == "重新评测"]
        self.assertEqual(retries, [reason["reason"]])

    def test_read_only_practice_key_stops_working_after_revocation(self):
        student, _ = self.student("key_student")
        key = self.request(
            student, "POST", "/api-keys", status=201,
            data={"name": "读取题目", "scopes": ["problems:read"]},
        )
        bearer = {"Authorization": f"Bearer {key['secret']}"}
        listed, = self.request(student, "GET", "/api-keys")
        self.assertEqual(listed["id"], key["id"])
        self.assertNotIn("secret", listed)
        self.request(self.client, "GET", "/problems", headers=bearer)
        self.request(self.client, "GET", "/users/me", headers=bearer, status=403)
        self.request(student, "DELETE", f"/api-keys/{key['id']}")
        self.request(self.client, "GET", "/problems", headers=bearer, status=401)
