import json
import os
import time
from unittest import skipUnless
from unittest.mock import patch

from backend import catalog, curriculum, evaluation, grading, model_client, student_runner
from test.support import ApiTestCase


class UpstreamExams(ApiTestCase):
    def test_assistant_can_read_the_upstream_function_beyond_the_first_page(self):
        student, _ = self.student("upstream_assistant")
        p = self.request(student, "GET", "/problems/E1016")
        path = p["entryFile"]
        self.assertGreater(p["files"][path].index("def nthroot_mod("), 12000)
        job = self.request(student, "POST", "/ai/messages", status=202, data={
            "problem_version_id": p["id"], "active_file": path, "files": p["files"],
            "message": "帮我定位模根函数。", "async": True,
        })
        replies = [({"action": "read", "file": path, "find": "def nthroot_mod("}, 3),
                   ({"action": "finish", "text": "已定位。"}, 3)]
        with (self.app.app_context(), patch.object(model_client, "configured", return_value=True),
              patch.object(model_client, "model_name", return_value="test"),
              patch.object(model_client, "chat", side_effect=replies) as chat):
            self.assertTrue(evaluation.work_once(job["id"]))
        page = json.loads(chat.call_args.args[0][-1]["content"])["result"]
        self.assertEqual(page["offset"], p["files"][path].index("def nthroot_mod("))
        self.assertTrue(page["text"].startswith("def nthroot_mod("))

    def test_original_sources_are_editable_and_reference_versions_are_private(self):
        student, _ = self.student("upstream_reader")
        originals = [p for p in curriculum.projects() if "原仓实战" in p[0]["tags"]]
        self.assertEqual({p[0]["id"] for p in originals}, {"E1015", "E1016"})
        for problem, hidden, reference in originals:
            with self.subTest(problem=problem["id"]):
                seen = self.request(student, "GET", "/problems/" + problem["id"])
                self.assertIn("原仓实战", seen["tags"])
                self.assertEqual(seen["files"][seen["entryFile"]], problem["files"][seen["entryFile"]])
                self.assertNotEqual(seen["files"][seen["entryFile"]], reference[seen["entryFile"]])
                self.assertIn(seen["benchmark"]["baseCommit"], seen["source"])
                self.assertTrue(grading.parse_private_tests(hidden))
                self.assertNotIn("reference_files", seen)
                self.assertNotIn("private_tests", seen)

    @skipUnless(os.getenv("CODELAB_VERIFY_UPSTREAM"), "Requires the v4 student and grading Docker images")
    def test_public_runs_and_independent_grading_before_and_after_repairs(self):
        student, _ = self.student("upstream_candidate")
        code = self.request(student, "POST", "/local-runner/pair", data={})["code"]
        device = self.app.test_client(use_cookies=False)
        connection = self.request(device, "POST", "/local-runner/connect", data={"code": code, "protocol": 4})
        auth = {"Authorization": "Runner " + connection["token"]}
        image = os.environ["CODELAB_STUDENT_IMAGE"]
        for problem, private, reference in curriculum.projects():
            for repaired in (False, True):
                with self.subTest(problem=problem["id"], repaired=repaired):
                    files = {**problem["files"], **(reference if repaired else {})}
                    self.request(device, "POST", "/local-runner/poll", data={}, headers=auth)
                    job = self.request(student, "POST", "/runs", status=202, data={
                        "async": True, "files": files, "problem_version_id": problem["id"] + "@v1.0",
                    })
                    task = self.take_task(device, auth)
                    ticket = {"id": task["id"], "nonce": task["nonce"]}
                    self.assertEqual(task["instruction"]["action"], "command")
                    self.assertEqual(task["project"], files)
                    last_ping = time.monotonic()
                    def heartbeat():
                        nonlocal last_ping
                        if time.monotonic() - last_ping > 3:
                            alive = self.request(device, "POST", "/local-runner/poll",
                                                 data={"busy": ticket}, headers=auth)
                            self.assertTrue(alive["active"])
                            last_ping = time.monotonic()
                    result = student_runner.execute(image, task, heartbeat)
                    self.assertFalse(result["timed_out"], result["output"])
                    self.assertEqual(result["code"] == 0, repaired, result["output"])
                    self.request(device, "POST", "/local-runner/result", headers=auth, data={**ticket, **result})
                    finished = self.request(student, "GET", "/jobs/" + job["job_id"])
                    self.assertEqual(finished["status"], "done" if repaired else "code_error")
                    with self.app.app_context():
                        stored = catalog.get_private_tests(problem["id"], problem["version"])
                        self.assertEqual(stored, private)
                        dims = grading.objective_scores(files, problem, stored, lambda: None)
                    self.assertEqual([d["id"] for d in dims], ["D1", "D2"])
                    self.assertEqual(all(d["score"] == 100 for d in dims), repaired, dims)
