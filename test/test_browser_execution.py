import time

from backend import evaluation, local_runner
from backend.core import db
from test.support import ApiTestCase


class BrowserExecutionTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.alice, _ = self.student("alice_browser")
        self.bob, _ = self.student("bobby_browser")
        self.problem = self.request(self.alice, "GET", "/problems/E1001")

    def start(self):
        result = self.request(self.alice, "POST", "/runs", status=202, data={
            "problem_version_id": self.problem["problem_version_id"], "files": self.problem["files"],
            "async": True, "browser": True,
        })
        return "/jobs/" + result["id"]

    def test_public_results_belong_only_to_the_active_browser_job(self):
        job = self.start()
        with self.app.app_context():
            local_runner.maintain()
            self.assertFalse(evaluation.work_once())
        task = self.request(self.alice, "GET", job)["browser_task"]
        self.assertEqual(task["runtime"], "node")
        self.assertEqual(task["files"], self.problem["files"])
        outcome = {"id": task["id"], "code": 1, "output": "one public check failed", "timed_out": False}
        self.request(self.bob, "GET", job, status=403)
        self.request(self.bob, "POST", job + "/browser-result", data=outcome, status=409)
        self.request(self.alice, "POST", job + "/browser-result", data={**outcome, "score": 100}, status=422)
        self.request(self.alice, "POST", job + "/browser-result", data=outcome)
        result = self.request(self.alice, "GET", job)
        self.assertEqual(result["status"], "code_error")
        self.assertNotIn("browser_task", result)
        self.request(self.alice, "POST", job + "/browser-result", data=outcome, status=409)
        self.assertEqual(self.request(self.alice, "GET", "/submissions"), [])

    def test_closed_tabs_release_slots_and_cancelled_jobs_ignore_late_results(self):
        job = self.start()
        task = self.request(self.alice, "GET", job)["browser_task"]
        self.request(self.alice, "POST", job + "/cancel", data={})
        self.request(self.alice, "POST", job + "/browser-result", data={
            "id": task["id"], "code": 0, "output": "", "timed_out": False}, status=409)
        expired = self.start()
        with self.app.app_context():
            db().execute("UPDATE local_tasks SET expires=?", (time.time() - 1,))
            db().commit()
            local_runner.maintain()
        self.assertEqual(self.request(self.alice, "GET", expired)["status"], "failed")
