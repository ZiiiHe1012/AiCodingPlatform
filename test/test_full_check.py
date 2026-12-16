import os
from unittest import skipUnless
from unittest.mock import patch

from backend import curriculum, evaluation
from test.support import ApiTestCase


class FullCheckTests(ApiTestCase):
    def test_full_check_accepts_only_the_pinned_public_command(self):
        student, _ = self.student("full_check_student")
        other, _ = self.student("full_check_other")
        submitted = {"problem_version_id": "E1015", "files": {"tests/test_candidate.py": "pass"}, "async": True}
        self.request(student, "POST", "/runs/full-check", data={**submitted, "problem_version_id": "E1002"}, status=400)
        self.request(student, "POST", "/runs/full-check", data={**submitted, "command": "pwd"}, status=400)
        job = self.request(student, "POST", "/runs/full-check", data=submitted, status=202)
        self.request(other, "GET", "/jobs/" + job["id"], status=403)
        admin = self.login_builtin("builtin-admin")
        queued = self.request(admin, "GET", "/admin/tasks")
        self.assertEqual(queued["queued_by_kind"]["full_check"], 1)
        self.assertEqual(queued["queued_by_kind"]["run"], 0)
        self.assertTrue(any(item["id"] == job["id"] and item["kind"] == "full_check" for item in queued["items"]))
        with self.app.app_context(), patch("backend.sandbox.sandbox", return_value={
                "code": 1, "timed_out": False, "output": "public assertion failed"}) as execute:
            self.assertTrue(evaluation.work_once(job["id"]))
        files, instruction, problem, _ = execute.call_args.args
        self.assertEqual(files, submitted["files"])
        self.assertEqual(instruction, {"action": "command", "argv": curriculum.full_check_command("E1015")})
        self.assertNotIn("private_tests", problem)
        result = self.request(student, "GET", "/jobs/" + job["id"])
        self.assertEqual(result["status"], "code_error")
        self.assertIn("public assertion failed", result["result"]["message"])
        self.assertEqual(self.request(admin, "GET", "/admin/tasks")["queued_by_kind"]["full_check"], 0)

    @skipUnless(os.getenv("CODELAB_VERIFY_UPSTREAM"), "Requires the trusted grading image")
    def test_both_original_checkouts_run_red_then_green(self):
        student, _ = self.student("full_check_originals")
        for problem, _, reference in curriculum.projects():
            if not curriculum.full_check_command(problem["id"]):
                continue
            for repaired in (False, True):
                with self.subTest(problem=problem["id"], repaired=repaired):
                    files = {**problem["files"], **(reference if repaired else {})}
                    result = self.request(student, "POST", "/runs/full-check", data={
                        "problem_version_id": problem["id"], "files": files})
                    self.assertEqual(result["status"], "done" if repaired else "code_error", result)
                    self.assertEqual(result["exit_code"], 0 if repaired else 1, result)
