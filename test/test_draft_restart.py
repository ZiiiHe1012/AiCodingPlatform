import json
from unittest.mock import patch

from backend.core import db
from test.support import ApiTestCase


class DraftRestartTests(ApiTestCase):
    def test_restart_practice_preserves_history_and_usage_but_starts_a_fresh_chat(self):
        student, sid = self.student("restart_practice")
        other, _ = self.student("restart_other")
        pid = "E1002"
        project = self.request(student, "GET", "/problems/" + pid)
        path = f"/drafts/{sid}:practice-{pid}:{pid}"
        draft = self.request(student, "PUT", path, data={
            "files": {**project["files"], "extra.py": "print(8)"}, "activeFile": "extra.py", "version": 0,
            "explanation": "notes", "aiHistory": [{"role": "user", "text": "a question"}],
        })
        args = {"versions": {pid: draft["version"]}, "problem_version": project["version"]}
        self.request(other, "POST", path + "/restart", data=args, status=403)
        self.request(student, "POST", path + "/restart", data={**args, "whole_exam": True}, status=422)
        self.request(student, "POST", path + "/restart", data={**args, "problem_version": "v0"}, status=409)
        self.request(student, "POST", path + "/restart", data={**args, "versions": {pid: True}}, status=422)
        self.request(self.login_builtin("builtin-admin"), "PUT", "/settings/ai",
                     data={"url": "https://mock.invalid/api", "name": "mock"})
        ask = {"files": {"answer.py": "pass"}, "problem_version_id": pid, "active_file": "answer.py"}
        with patch("backend.model_client.chat", return_value=({"action": "finish", "text": "previous answer"}, 50)) as chat:
            self.request(student, "POST", "/ai/messages", data={**ask, "message": "first question"})
            usage = self.request(student, "GET", "/ai/usage?scope=practice-" + pid)
            self.request(student, "POST", path + "/restart", data=args)
            self.assertEqual(self.request(student, "GET", "/ai/usage?scope=practice-" + pid), usage)
            reply = self.request(student, "POST", "/ai/messages", data={**ask, "message": "fresh turn"})
            self.assertNotIn("previous answer", chat.call_args.args[0][1]["content"])
        job = self.request(student, "GET", "/jobs/" + reply["job_id"])
        snapshots = [json.loads(e["detail"]) for e in job["events"] if e["event"] == "AI 累计用量"]
        self.assertEqual(snapshots, [{
            "scope": "practice-E1002", "problem_id": pid, "state": "done", "thread": 2,
            "strength": "high", "problem_requests": 2, "problem_tokens": 100,
            "scope_requests": 2, "scope_tokens": 100,
        }])
        self.request(student, "POST", path + "/restart", data=args, status=409)
        current = self.request(student, "GET", path)
        self.assertEqual((current["files"], current["activeFile"]), (project["files"], project["entryFile"]))
        self.assertEqual((current["version"], current["explanation"], current["aiHistory"]), (2, "", []))
        listed = self.request(student, "GET", "/problems?view=summary&q=E1002")
        self.assertIsNone(listed["items"][0]["draftAt"])
        restored = self.request(student, "POST", path + "/restore", data={"version": 1, "expected_version": 2})
        for field in ("files", "activeFile", "explanation", "aiHistory"):
            self.assertEqual(restored[field], draft[field])

    def test_whole_exam_is_atomic_and_bound_to_the_active_student_and_published_templates(self):
        student, sid = self.student("restart_exam")
        other, _ = self.student("exam_peer")
        room = self.request(self.teacher, "POST", "/classes", data={"name": "Restart"}, status=201)
        for member in (student, other):
            self.request(member, "POST", "/classes/join", data={"code": room["code"]})
        ids = ["E1002", "E1001"]
        exam = self.request(self.teacher, "POST", "/exams", data={
            "classId": room["id"], "problemIds": ids, "weights": [50, 50], "title": "Reset", "durationMinutes": 45,
        }, status=201)
        eid = exam["id"]
        root = "/exams/" + eid
        self.request(self.teacher, "POST", root + "/publish", data={})
        paper = self.request(student, "GET", root)
        lease = self.request(student, "POST", root + "/sessions", data={"client_id": "tab"})
        headers = {"X-Exam-Session": lease["session_id"]}
        paths = [f"/drafts/{sid}:{eid}:{pid}" for pid in ids]
        starter = paper["snapshots"][0]
        first = {"version": 0, "files": starter["files"], "activeFile": starter["entryFile"]}
        self.request(student, "PUT", paths[0], headers=headers, data=first)
        self.assertIsNone(self.request(student, "GET", root)["resumeProblemId"])
        for i in range(2):
            self.request(student, "PUT", paths[i], headers=headers, data={
                "version": 1 - i, "files": {"work.py": str(i)}, "activeFile": "work.py"})
        self.assertEqual(self.request(student, "GET", root)["resumeProblemId"], ids[1])
        self.assertIsNone(self.request(other, "GET", root)["resumeProblemId"])
        restart = paths[0] + "/restart"
        versions = self.request(student, "GET", root + "/answer-summary")["versions"]
        args = {"problem_version": starter["version"], "whole_exam": True, "versions": versions}
        self.request(student, "POST", restart, data=args, status=409)
        self.request(other, "POST", restart, data=args, headers=headers, status=403)
        self.request(student, "POST", restart, headers=headers, data={**args, "versions": {ids[0]: 2}}, status=422)
        self.request(student, "POST", restart, headers=headers, data={
            **args, "versions": {**versions, ids[1]: 9}}, status=409)
        self.assertEqual(self.request(student, "GET", paths[0])["files"], {"work.py": "0"})
        self.request(student, "POST", restart, headers=headers, data={
            "problem_version": starter["version"], "versions": {ids[0]: 2}})
        self.assertEqual(self.request(student, "GET", paths[1])["files"], {"work.py": "1"})
        args["versions"] = self.request(student, "GET", root + "/answer-summary")["versions"]
        self.request(student, "POST", restart, data=args, headers=headers)
        fresh = self.request(student, "GET", root)
        self.assertEqual(fresh["end"], paper["end"])
        self.assertIsNone(fresh["resumeProblemId"])
        for i, p in enumerate(paper["snapshots"]):
            self.assertEqual(self.request(student, "GET", paths[i])["files"], p["files"])
        summary = self.request(student, "GET", root + "/answer-summary")
        self.assertFalse(any(item["answered"] for item in summary["items"]))
        self.request(student, "POST", root + "/answer-sheet", data={"versions": summary["versions"]},
                     headers=headers, status=201)
        self.request(student, "POST", restart, data={**args, "versions": summary["versions"]}, headers=headers, status=409)

    def test_large_project_reset_is_a_compact_version_and_restores_added_files(self):
        student, sid = self.student("large_reset")
        pid = "E1015"
        problem = self.request(student, "GET", "/problems/" + pid)
        path = f"/drafts/{sid}:practice-{pid}:{pid}"
        self.request(student, "PUT", path, data={"files": {"add.py": "pass"}, "activeFile": "add.py",
                     "version": 0, "baseVersion": problem["version"]})
        self.request(student, "POST", path + "/restart", data={"problem_version": problem["version"], "versions": {pid: 1}})
        self.assertEqual(self.request(student, "GET", path)["files"], problem["files"])
        with self.app.app_context():
            self.assertLess(db().execute("SELECT max(length(data)) FROM drafts").fetchone()[0], 1000)
        restored = self.request(student, "POST", path + "/restore", data={"version": 1, "expected_version": 2})
        self.assertEqual(restored["files"], {**problem["files"], "add.py": "pass"})
