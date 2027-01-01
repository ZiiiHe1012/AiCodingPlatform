import ast
import json
import os
import time
from unittest import skipUnless
from unittest.mock import patch

from backend import catalog, curriculum, evaluation, grading, model_client, student_runner
from backend.core import db
from test.support import ApiTestCase


class UpstreamExams(ApiTestCase):
    def test_partial_saves_preserve_complete_old_versions_and_reject_stale_bases(self):
        student, uid = self.student("large_draft")
        p = self.request(student, "GET", "/problems/E1036")
        path = f"/drafts/{uid}:practice-E1036:E1036"
        filename = "tests/test_candidate.py"
        changes = {filename: "def test_added(): pass"}
        draft = {"baseVersion": p["version"], "activeFile": filename, "version": 0, "files": changes}
        self.request(student, "PUT", path, data={**draft, "baseVersion":"v0.1"}, status=409)
        receipt = self.request(student, "PUT", path, data=draft)
        self.assertEqual(receipt["version"], 1)
        self.assertNotIn("files", receipt)
        self.assertEqual(self.request(student, "GET", path)["files"], p["files"] | changes)
        slim = self.request(student, "GET", path + "?view=changes")
        self.assertEqual((slim["files"], slim["baseVersion"]), (changes, p["version"]))
        data = {**draft, "problem_version_id": "E1036", "explanation": "\n".join(
            "## " + label + "\n已经逐一核对文件修改和回归测试的结果" for label in curriculum.EVIDENCE_FIELDS)}
        result = self.request(student, "POST", "/submissions", data=data, status=202,
                              headers={"Idempotency-Key": "partial"})
        self.assertEqual(result["files"], p["files"] | changes)
        self.request(student, "PUT", path, data={**draft, "files": {}, "version": 1})
        self.assertEqual(self.request(student, "GET", path)["files"], p["files"])
        restored = self.request(student, "POST", path + "/restore", data={"version": 1, "expected_version": 2})
        self.assertEqual(restored["files"], p["files"] | changes)
        self.assertEqual(restored["version"], 3)
        with self.app.app_context():
            sizes = db().execute("SELECT length(data) FROM drafts WHERE user_id=?", (uid,)).fetchall()
            self.assertEqual(len(sizes), 3)
            self.assertLess(max(row[0] for row in sizes), 1000)

    def test_mixed_catalog_and_editable_source_counts(self):
        student, _ = self.student("verified_reader")
        catalog_page = self.request(student, "GET", "/problems?view=summary&page_size=100")
        self.assertEqual(catalog_page["total"], 36)
        upstream = [p for p in catalog_page["items"] if p["id"] in curriculum.UPSTREAM_IDS]
        self.assertEqual(len({p["benchmark"]["instanceId"] for p in upstream}), 22)
        self.assertEqual(sum(p["benchmark"]["difficulty"] == ">4 hours" for p in upstream), 3)
        registry = json.loads((curriculum.ROOT.parent / "runner/upstream/registry.json").read_text())
        for p, _, reference in curriculum.projects():
            with self.subTest(pid=p["id"]):
                self.assertEqual(p["difficulty"], "困难")
                self.assertTrue(p["requiresHumanReview"])
                self.assertFalse(catalog.problems_with(p))
                editable = set(registry[p["id"]]["editable"])
                self.assertLessEqual(set(reference), editable)
                count = 0
                for path in editable:
                    self.assertNotIn("tests", path.split("/"))
                    text = p["files"][path]
                    docs = {i for node in ast.walk(ast.parse(text)) if isinstance(node, ast.Expr)
                            and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)
                            for i in range(node.lineno, node.end_lineno + 1)}
                    count += sum(i not in docs and bool(s.strip()) and not s.lstrip().startswith("#")
                                 for i, s in enumerate(text.splitlines(), 1))
                self.assertEqual(p["codeLines"], count)
                self.assertGreaterEqual(count, 10000)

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
        self.assertEqual({p[0]["id"] for p in originals}, curriculum.UPSTREAM_IDS)
        for problem, hidden, reference in originals:
            with self.subTest(problem=problem["id"]):
                seen = self.request(student, "GET", "/problems/" + problem["id"])
                self.assertIn("原仓实战", seen["tags"])
                self.assertEqual(seen["files"][seen["entryFile"]], problem["files"][seen["entryFile"]])
                self.assertNotEqual(seen["files"][seen["entryFile"]], reference[seen["entryFile"]])
                self.assertIn(seen["benchmark"]["baseCommit"], seen["source"])
                self.assertTrue(json.loads(hidden["cases.json"]))
                self.assertNotIn("reference_files", seen)
                self.assertNotIn("private_tests", seen)

    @skipUnless(os.getenv("CODELAB_VERIFY_UPSTREAM"), "Requires the student and v6 grading Docker images")
    def test_public_runs_and_independent_grading_before_and_after_repairs(self):
        student, _ = self.student("upstream_candidate")
        code = self.request(student, "POST", "/local-runner/pair", data={})["code"]
        device = self.app.test_client(use_cookies=False)
        connection = self.request(device, "POST", "/local-runner/connect", data={"code": code, "protocol": 5})
        auth = {"Authorization": "Runner " + connection["token"]}
        image = os.environ["CODELAB_STUDENT_IMAGE"]
        for problem, private, reference in curriculum.projects():
            plan = grading.parse_private_tests(private, upstream=True)
            for repaired in (False, True):
                with self.subTest(problem=problem["id"], repaired=repaired):
                    files = {**problem["files"], **(reference if repaired else {})}
                    self.request(device, "POST", "/local-runner/poll", data={}, headers=auth)
                    job = self.request(student, "POST", "/runs", status=202, data={
                        "async": True, "files": files, "problem_version_id": problem["id"] + "@" + problem["version"],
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
                        results = grading.verified_outcomes(files, problem, plan, lambda: None)
                    if not repaired:
                        original = results
                        continue
                    for group, names in results.items():
                        for name, status in names.items():
                            with self.subTest(group=group, test=name):
                                previous = original[group][name]
                                if previous == status == "S":
                                    self.skipTest("测试依赖在原版与参考修复环境中均不可用")
                                if group == "PASS_TO_PASS":
                                    self.assertEqual(previous, "P")
                                self.assertEqual(status, "P")
                    rows = grading.transition_scores(original, results, problem["weights"])
                    self.assertEqual([row["score"] for row in rows], [100, 100])
