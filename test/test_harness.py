import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from unittest import TestCase
from unittest.mock import Mock, patch

from backend import evaluation, harness, model_client
from backend.core import db
from backend.sandbox import Interrupted, RunnerUnavailable, ServiceFault
from test.support import ApiTestCase


FINISH = {"action": "finish", "text": "完成"}
EDIT = {"action": "edit", "file": "a.py", "before": "0", "after": "1"}


class HarnessTests(TestCase):
    def setUp(self):
        self.data = {
            "files": {"a.py": "a = 0", "b.py": "# 调用\nprint(a)"},
            "message": "定位变量", "active": "a.py", "problem": {"title": "变量", "requirements": []},
            "rules": {"aiStrength": "high"},
        }
        self.runner = Mock(return_value={"code": 0, "output": "ok", "timed_out": False})
        self.event = Mock()
        self.check = Mock()

    def turn(self, *actions):
        self.model = Mock(side_effect=[(a, 1) for a in actions])
        return harness.run_turn(self.data, call=self.model, run_test=self.runner, event=self.event, check=self.check)

    def messages(self, i=-1):
        return self.model.call_args_list[i].args[1]

    def test_search_tracks_edits_and_reverts_without_mutating_inputs(self):
        search = {"action": "search", "find": "1"}
        result = self.turn(search, EDIT, search, {**EDIT, "before": "1", "after": "0"}, FINISH)
        self.assertEqual(json.loads(self.messages(1)[-1]["content"])["result"], [])
        self.assertEqual(json.loads(self.messages(3)[-1]["content"])["result"],
                         [{"file": "a.py", "line": 1, "offset": 4}])
        self.assertEqual(result["changes"], {})
        self.assertEqual(self.data["files"]["a.py"], "a = 0")

    def test_scoped_tools_are_not_advertised_or_executed(self):
        for policy, forbidden in [({"aiStrength": "low"}, ["edit", "write", "test"]),
                                  ({"aiStrength": "medium"}, ["write"]),
                                  ({"aiContext": "当前文件"}, ["test"])]:
            for name in forbidden:
                with self.subTest(policy=policy, name=name):
                    self.data["rules"] = {"aiStrength": "high", **policy}
                    result = self.turn({**EDIT, "action": name, "content": "wrong"}, FINISH)
                    self.assertNotIn(f'"action":"{name}"', self.messages(0)[0]["content"])
                    self.assertEqual(result["changes"], {})
        self.runner.assert_not_called()

    def test_unlisted_paths_and_overlapping_edits_do_not_write(self):
        with self.assertRaises(ServiceFault):
            self.turn({**EDIT, "file": "../outside.py"})
        self.data["files"]["a.py"] = "aaa"
        result = self.turn({**EDIT, "before": "aa"}, FINISH)
        self.assertEqual(result["changes"], {})
        self.assertIn("无法唯一定位", self.messages()[-1]["content"])

    def test_repeated_tests_only_run_for_new_content(self):
        test = {"action": "test"}
        self.turn(test, test, EDIT, test, FINISH)
        self.assertEqual(self.runner.call_count, 2)
        self.runner.side_effect = RunnerUnavailable("离线")
        result = self.turn(test, test, FINISH)
        self.assertEqual(self.runner.call_count, 3)
        self.assertIn("未执行", result["text"])
        self.assertNotIn('"action":"test"', self.messages(1)[0]["content"])

    def test_final_step_does_not_launch_a_new_tool(self):
        self.data["rules"]["max_steps"] = 2
        result = self.turn(EDIT, {"action": "test"})
        self.assertIn("已结束工具调用", self.messages()[0]["content"])
        self.assertEqual(result["changes"], {"a.py": "a = 1"})
        self.assertEqual(result["tokens"], 2)
        self.runner.assert_not_called()

    def test_cancel_between_response_and_tool(self):
        self.check.side_effect = [None, Interrupted("cancelled")]
        with self.assertRaises(Interrupted):
            self.turn({"action": "test"})
        self.runner.assert_not_called()

    def test_compaction_keeps_whole_pairs_and_evicted_code_can_be_read_again(self):
        self.data["rules"]["read_size"] = 4000
        self.data["files"]["b.py"] = "".join(ch * 4000 for ch in "abcd")
        read = {"action": "read", "file": "b.py"}
        self.turn(EDIT, *[{**read, "offset": i * 4000} for i in range(4)], read, FINISH)
        prompt = json.loads(self.messages()[1]["content"])
        self.assertEqual(prompt["active_content"], "a = 1")
        self.assertEqual(prompt["changed_files"], ["a.py"])
        pairs = self.messages()[2:]
        self.assertEqual([m["role"] for m in pairs], ["assistant", "user"] * 3)
        self.assertEqual(json.loads(pairs[-1]["content"])["result"]["text"], "a" * 4000)
        self.assertNotIn("b" * 4000, str(pairs))


class HarnessWorkerTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.student_client, _ = self.student("harness_student")
        self.job = self.request(self.student_client, "POST", "/ai/messages", status=202, data={
            "async": True, "problem_version_id": "E1002", "files": {"a.py": "a = 0"},
            "active_file": "a.py", "message": "测试代码",
        })["id"]

    def test_takeover_reuses_confirmed_model_and_test_results(self):
        outcome = {"code": 1, "output": "start" + "测" * 5000 + "🔥last", "timed_out": True}
        with (self.app.app_context(),
              patch.object(model_client, "model_options", return_value={"url": "https://model.invalid", "name": "m"}),
              patch.object(model_client, "chat", side_effect=[(EDIT, 7), ({"action": "test"}, 2), (FINISH, 3)]) as chat,
              patch.object(evaluation, "_terminal", return_value=outcome) as runner):
            with patch.object(evaluation, "_finish", side_effect=Interrupted("worker stopped")):
                with self.assertRaises(Interrupted):
                    evaluation.work_once(self.job)
            db().execute("UPDATE evaluation_jobs SET lease=0 WHERE id=?", (self.job,))
            db().commit()
            self.assertTrue(evaluation.work_once(self.job))
        self.assertEqual(chat.call_count, 3)
        runner.assert_called_once()
        feedback = json.loads(chat.call_args.args[0][-1]["content"])["result"]
        self.assertIn("超过运行限时", feedback)
        self.assertIn("start", feedback)
        self.assertIn("characters omitted", feedback)
        self.assertTrue(feedback.endswith("🔥last"))
        job = self.request(self.student_client, "GET", "/jobs/" + self.job)
        self.assertEqual(job["status"], "done", job["error"])
        self.assertEqual(job["result"]["changes"], {"a.py": "a = 1"})
        self.assertEqual(sum(e["event"] == "执行公开测试" for e in job["events"]), 1)
        usage = self.request(self.student_client, "GET", "/ai/usage?scope=practice-E1002")
        self.assertEqual((usage["requests"], usage["tokens"], usage["reserved_tokens"]), (1, 12, 0))

    def test_gateway_roundtrip_with_invalid_reply_and_search(self):
        requests = []
        replies = iter(["broken", json.dumps({"action": "search", "find": "0"}), json.dumps(FINISH)])

        class Gateway(BaseHTTPRequestHandler):
            def do_POST(self):
                requests.append((self.headers["Idempotency-Key"], json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"usage": {"total_tokens": 5},
                    "choices": [{"message": {"content": next(replies)}}]}).encode())

            def log_message(self, *args):
                pass

        with HTTPServer(("127.0.0.1", 0), Gateway) as server:
            thread = Thread(target=server.serve_forever)
            thread.start()
            try:
                config = {"url": f"http://127.0.0.1:{server.server_port}/chat", "name": "test", "key": ""}
                with self.app.app_context(), patch.object(model_client, "model_options", return_value=config):
                    evaluation.work_once(self.job)
            finally:
                server.shutdown()
                thread.join()
        job = self.request(self.student_client, "GET", "/jobs/" + self.job)
        self.assertEqual(job["status"], "done", job["error"])
        self.assertEqual(job["result"]["tokens"], 15)
        self.assertEqual(len({key for key, _ in requests}), 3)
        self.assertIn("a.py", requests[-1][1]["messages"][-1]["content"])
