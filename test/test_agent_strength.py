import json
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from backend import evaluation, model_client
from test.support import ApiTestCase


class AgentStrengthTests(ApiTestCase):
    settings = "/settings/agent-strength"

    def test_strength_is_staff_only_and_capped_by_platform_and_exam(self):
        student, _ = self.student("strength_student")
        admin = self.login_builtin("builtin-admin")
        self.assertEqual(self.request(self.teacher, "GET", self.settings), {"strength": "high"})
        self.request(student, "PUT", self.settings, data={"strength": "high"}, status=403)
        self.request(student, "POST", "/mock-exams", data={"aiStrength": "high"}, status=403)
        self.request(student, "POST", "/mock-exams", data={"aiMode": "仅分析建议"}, status=403)
        room = self.request(self.teacher, "POST", "/classes", status=201, data={"name": "强度测试班"})
        self.request(student, "POST", "/classes/join", data={"code": room["code"]})
        now = datetime.now(timezone.utc)
        draft = self.request(self.teacher, "POST", "/exams", status=201, data={
            "title": "辅助规则考试", "start": now.isoformat(), "end": (now + timedelta(hours=1)).isoformat(),
            "classId": room["id"], "problemIds": ["E1002"], "weights": [100], "aiMode": "仅分析建议",
        })
        path = "/exams/" + draft["id"]
        self.assertEqual(draft["aiStrength"], "low")
        self.request(student, "PATCH", path, data={"aiStrength": "high"}, status=403)
        self.request(admin, "PATCH", path, data={"aiStrength": "medium"})
        self.request(self.teacher, "POST", path + "/publish", data={})
        for staff, level, expected in [(admin, "high", "medium"), (self.teacher, "low", "low")]:
            self.request(staff, "PUT", self.settings, data={"strength": level})
            usage = self.request(student, "GET", "/ai/usage?scope=" + draft["id"])
            self.assertEqual(usage["strength"], expected)
            practice = self.request(student, "GET", "/ai/usage?scope=practice-E1002")
            self.assertEqual(practice["strength"], level)
        self.request(self.teacher, "PUT", self.settings, data={"strength": []}, status=422)
        self.assertEqual(self.request(admin, "GET", self.settings), {"strength": "low"})
        self.request(admin, "PATCH", path, data={"aiStrength": "high"}, status=409)

    def test_queued_policy_controls_file_suggestions(self):
        student, user = self.student("strength_work")
        path = "app/payments.py"
        original = "def total(a, b):\n    return a - b\n"
        updated = original.replace("a - b", "a + b")
        draft_path = f"/drafts/{user}:practice-E1002:E1002"
        draft = self.request(student, "PUT", draft_path, data={
            "version": 0, "files": {path: original}, "activeFile": path,
        })
        edit = {"action": "edit", "file": path, "before": "a - b", "after": "a + b"}
        needed = {**edit, "reason": "学生已定位到返回值中的运算符。"}
        write = {"action": "write", "file": path, "content": updated}
        for level, action, allowed in [
                ("low", write, False), ("low", needed, False), ("low", {"action": "test"}, False),
                ("medium", write, False), ("medium", edit, False), ("medium", {**needed, "before": original}, False),
                ("medium", needed, True), ("high", write, True)]:
            with self.subTest(level=level, action=action):
                self.request(self.teacher, "PUT", self.settings, data={"strength": level})
                job = self.request(student, "POST", "/ai/messages", status=202, data={
                    "async": True, "problem_version_id": "E1002", "files": draft["files"], "active_file": path,
                    "message": "我把问题定位到返回值了，怎样才能得到两数之和？", "aiStrength": "high",
                })
                self.request(self.teacher, "PUT", self.settings, data={"strength": "high"})
                replies = [(action, 3), ({"action": "finish", "text": "用两个正数检查返回值。"}, 4)]
                with (self.app.app_context(), patch.object(model_client, "model_options",
                      return_value={"url": "https://model.invalid", "name": "offline"}),
                      patch.object(model_client, "chat", side_effect=replies) as chat,
                      patch.object(evaluation, "_terminal") as runner):
                    self.assertTrue(evaluation.work_once(job["id"]))
                runner.assert_not_called()
                self.assertIn(model_client.ASSISTANCE_PROMPTS[level], chat.call_args.args[0][0]["content"])
                result = self.request(student, "GET", "/jobs/" + job["id"])
                self.assertEqual(result["status"], "done", result["error"])
                self.assertEqual(result["result"]["changes"], {path: updated} if allowed else {})
                self.assertEqual(result["result"]["text"], replies[-1][0]["text"])
                self.assertEqual(self.request(student, "GET", draft_path), draft)

        # Each successful job used two model steps, including rejected tool calls.
        pending = self.request(student, "POST", "/ai/messages", status=202, data={
            "async": True, "problem_version_id": "E1002", "files": draft["files"],
            "active_file": path, "message": "请再解释一下。",
        })
        url = "/jobs/" + pending["id"]
        for _ in range(2):
            self.request(student, "POST", url + "/cancel", data={})
        events = self.request(student, "GET", url)["events"]
        snapshots = [json.loads(e["detail"]) for e in events if e["event"] == "AI 累计用量"]
        self.assertEqual(len(snapshots), 1)
        self.assertEqual(snapshots[0]["state"], "cancelled")
        self.assertEqual(snapshots[0]["problem_requests"], 8)
        self.assertEqual(snapshots[0]["problem_tokens"], 56)
