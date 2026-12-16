from concurrent.futures import ThreadPoolExecutor
import json
from unittest.mock import patch

from backend import evaluation, model_client
from test.support import ApiTestCase


class AgentWorkflowTests(ApiTestCase):
    def run_turn(self, replies, **options):
        student, _ = self.student("review_project")
        job = self.request(student, "POST", "/ai/messages", status=202, data={
            "async": True, "problem_version_id": "E1015", "active_file": "src.py",
            "files": {"src.py": "value = 0\n"}, "message": "Review the call chain.", **options,
        })
        with (self.app.app_context(),
              patch.object(model_client, "model_options", return_value={"url": "https://model.invalid", "name": "offline"}),
              patch.object(model_client, "chat", side_effect=replies) as chat,
              patch.object(evaluation, "_terminal") as runner):
            self.assertTrue(evaluation.work_once(job["id"]))
            runner.assert_not_called()
        self.assertEqual(chat.call_count, len(replies))
        result = self.request(student, "GET", "/jobs/" + job["id"])
        usage = self.request(student, "GET", "/ai/usage?scope=practice-E1015")
        self.assertEqual(usage["requests"], len(replies))
        self.assertEqual(usage["reserved_tokens"], 0)
        return result, chat

    def test_read_only_shortcut_recovers_without_executing_tools_or_replaying_reads(self):
        invalid = model_client.InvalidModelResponse("multiple actions")
        invalid.usage = 30
        result, chat = self.run_turn([
            ({"action": "read", "file": "src.py"}, 10), invalid,
            ({"action": "write", "file": "src.py", "content": "unexpected"}, 20),
            ({"action": "finish", "text": "The value is constant."}, 15),
        ], analysis_only=True)
        self.assertEqual(result["status"], "done", result["error"])
        self.assertEqual(result["result"]["text"], "The value is constant.")
        self.assertEqual(result["result"]["changes"], {})
        self.assertEqual(result["result"]["tokens"], 75)
        self.assertEqual(len({c.kwargs["request_key"] for c in chat.call_args_list}), 4)

    def test_repeated_invalid_answers_stop_and_keep_validated_edits(self):
        invalid = model_client.InvalidModelResponse("invalid response")
        result, _ = self.run_turn([
            ({"action": "edit", "file": "src.py", "before": "= 0", "after": "= 1"}, 12),
            invalid, invalid,
        ])
        self.assertEqual(result["status"], "done")
        self.assertEqual(result["result"]["changes"], {"src.py": "value = 1\n"})
        self.assertIn("预览", result["result"]["text"])

    def test_blank_summary_is_retried_without_replaying_a_change(self):
        result, _ = self.run_turn([
            ({"action": "edit", "file": "src.py", "before": "= 0", "after": "= 1"}, 12),
            ({"action": "finish", "text": "  "}, 4),
            ({"action": "finish", "text": "Updated the value."}, 10),
        ])
        self.assertEqual(result["result"]["changes"], {"src.py": "value = 1\n"})
        self.assertEqual(result["result"]["tokens"], 26)

    def test_read_only_shortcut_requests_a_summary_before_running_out_of_steps(self):
        result, chat = self.run_turn([
            *[({"action": "read", "file": "src.py"}, 10)] * 3,
            ({"action": "finish", "text": "Only src.py defines value."}, 14),
        ], analysis_only=True)
        self.assertIn("已结束工具调用", chat.call_args.args[0][0]["content"])
        self.assertEqual(result["result"]["changes"], {})
        self.assertEqual(result["result"]["tokens"], 44)

    def test_edit_in_a_large_file_preserves_the_rest(self):
        source = "# earlier lines\n" * 9000 + "value = 0\n"
        result, _ = self.run_turn([
            ({"action": "edit", "file": "src.py", "before": "= 0", "after": "= 1"}, 12),
            ({"action": "finish", "text": "done"}, 7),
        ], files={"src.py": source})
        self.assertEqual(result["status"], "done", result["error"])
        self.assertEqual(result["result"]["changes"]["src.py"], source.replace("= 0", "= 1"))

    def test_assistant_uses_the_task_and_tests_its_edit_before_student_acceptance(self):
        student, user_id = self.student("ai_student")
        problem = self.request(student, "GET", "/problems/E1002")
        path = problem["entryFile"]
        original = "def payment_total(items):\n    return 0\n"
        updated = original.replace("return 0", "return sum(items)")
        draft_url = f"/drafts/{user_id}:practice-E1002:E1002"
        draft = self.request(student, "PUT", draft_url, data={
            "version": 0, "files": {path: original}, "activeFile": path,
        })
        device, headers = self.pair_runner(student)
        job = self.request(student, "POST", "/ai/messages", status=202, data={
            "async": True, "problem_version_id": problem["problem_version_id"],
            "files": draft["files"], "active_file": path, "message": "请帮我检查付款总额。",
        })
        self.assertEqual(job["status"], "queued")
        replies = [
            ({"action": "read", "file": path}, 5),
            ({"action": "edit", "file": path, "before": "return 0", "after": "return sum(items)"}, 5),
            ({"action": "test"}, 5),
            ({"action": "finish", "text": "已形成修改建议。"}, 5),
        ]
        with (
            patch.object(model_client, "model_options", return_value={"url": "https://model.invalid", "name": "offline"}),
            patch.object(model_client, "chat", side_effect=replies) as chat,
            ThreadPoolExecutor(max_workers=1) as pool,
        ):
            future = pool.submit(self.app.test_cli_runner().invoke, args=["worker", "--once"])
            task = self.take_task(device, headers)
            self.request(device, "POST", "/local-runner/result", headers=headers, data={
                "id": task["id"], "nonce": task["nonce"], "code": 0, "output": "fixture passed", "timed_out": False,
            })
            worker = future.result(timeout=5)
        self.assertEqual(worker.exit_code, 0, worker.output)
        finished = self.request(student, "GET", f"/jobs/{job['job_id']}")
        self.assertEqual(finished["status"], "done", finished["error"])
        self.assertEqual(finished["result"]["changes"], {path: updated})
        self.assertEqual(finished["result"]["tokens"], 20)
        self.assertEqual(finished["result"]["text"], "已形成修改建议。")
        self.assertEqual(chat.call_count, len(replies))
        prompt = json.loads(chat.call_args_list[0].args[0][1]["content"])
        self.assertEqual(prompt["task"], problem["title"])
        self.assertEqual(prompt["requirements"], problem["requirements"])
        self.assertEqual(prompt["active_content"], original)
        self.assertEqual(task["project"][path], updated)
        feedback = json.loads(chat.call_args.args[0][-1]["content"])
        self.assertIn("fixture passed", feedback["result"])
        self.assertEqual(self.request(student, "GET", draft_url), draft)
