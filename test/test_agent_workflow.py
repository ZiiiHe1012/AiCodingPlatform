from concurrent.futures import ThreadPoolExecutor
import json
from unittest.mock import patch

from backend import evaluation, model_client
from backend.sandbox import Interrupted, ServiceFault, TransientServiceFault
from test.support import ApiTestCase


class AgentWorkflowTests(ApiTestCase):
    def run_turn(self, replies, *, expected_requests=1, **options):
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
        self.assertEqual(usage["requests"], expected_requests)
        self.assertEqual((usage["reserved_requests"], usage["reserved_tokens"]), (0, 0))
        if expected_requests == 0:
            self.assertEqual(usage["tokens"], sum(r[1] for r in replies if isinstance(r, tuple)))
        return result, chat

    def test_transient_retry_preserves_edit_and_charges_turn_once(self):
        with patch("backend.evaluation.time.sleep") as sleep:
            result, chat = self.run_turn([
                ({"action": "edit", "file": "src.py", "before": "= 0", "after": "= 1"}, 12),
                TransientServiceFault("timeout"), TransientServiceFault("HTTP 503"),
                ({"action": "finish", "text": "Updated."}, 8),
            ], expected_requests=1)
        self.assertEqual(result["status"], "done")
        self.assertEqual(result["result"]["changes"], {"src.py": "value = 1\n"})
        self.assertEqual(result["result"]["tokens"], 20)
        first, second, third, fourth = chat.call_args_list
        self.assertNotEqual(first.kwargs["request_key"], second.kwargs["request_key"])
        self.assertEqual(second, third)
        self.assertEqual(third, fourth)
        self.assertEqual(sum(c.args[0] for c in sleep.call_args_list), 7)

    def test_retry_limit_releases_reservation_and_propagates_last_error(self):
        with patch("backend.evaluation.time.sleep"):
            result, _ = self.run_turn([TransientServiceFault(str(i)) for i in range(3)], expected_requests=0)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["error"], "2")

    def test_failure_after_read_keeps_tokens_but_releases_request(self):
        result, _ = self.run_turn([
            ({"action": "read", "file": "src.py"}, 11), ServiceFault("HTTP 401"),
        ], expected_requests=0)
        self.assertEqual(result["status"], "failed")

    def test_cancel_after_read_releases_request(self):
        result, _ = self.run_turn([
            ({"action": "read", "file": "src.py"}, 11), Interrupted("cancelled"),
        ], expected_requests=0)
        self.assertEqual(result["status"], "cancelled")

    def test_permanent_failure_is_not_retried(self):
        result, _ = self.run_turn([ServiceFault("HTTP 401")], expected_requests=0)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["error"], "HTTP 401")

    def test_cancel_during_retry_delay(self):
        def cancel():
            raise Interrupted("cancelled")

        with (patch.object(model_client, "chat", side_effect=TransientServiceFault("timeout")) as chat,
              patch("backend.evaluation.time.sleep") as sleep,
              self.assertRaises(Interrupted)):
            evaluation._assistant_chat([], 128, cancel, model="offline", request_key="step")
        chat.assert_called_once()
        sleep.assert_called_once_with(0.25)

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

    def test_same_function_by_name_or_offset_stops_and_keeps_edits(self):
        source = "#" * 12000 + "\ndef get_unpacked_marks(obj):\n    pass\n"
        read = {"action": "read", "file": "src.py", "find": "def get_unpacked_marks"}
        result, chat = self.run_turn([
            ({"action": "edit", "file": "src.py", "before": "pass", "after": "return []"}, 5),
            (read, 5), (read, 5),
            ({"action": "read", "file": "src.py", "offset": 12001}, 5),
            (read, 5), (read, 5),
        ], files={"src.py": source})
        self.assertEqual(result["status"], "done", result["error"])
        self.assertIn("已停止", result["result"]["text"])
        self.assertEqual(result["result"]["changes"]["src.py"], source.replace("pass", "return []"))
        messages = chat.call_args.args[0]
        self.assertIn("已结束工具调用", messages[0]["content"])
        self.assertEqual(sum("get_unpacked_marks(obj)" in m["content"] for m in messages), 1)

    def test_new_pages_and_changed_files_are_readable_after_duplicates(self):
        read = {"action": "read", "file": "src.py"}
        source = "a" * 4000 + "b" * 4000 + "c" * 3999 + "!"
        result, chat = self.run_turn([
            (read, 4), (read, 4), ({**read, "offset": 4000}, 4),
            ({**read, "offset": 2000}, 4), ({**read, "offset": 8000}, 4),
            ({"action": "edit", "file": "src.py", "before": "!", "after": "?"}, 4),
            ({**read, "offset": 8000}, 4), ({"action": "finish", "text": "Updated."}, 4),
        ], files={"src.py": source})
        self.assertEqual(result["result"]["text"], "Updated.")
        feedback = [json.loads(m["content"])["result"] for m in chat.call_args.args[0][2:] if m["role"] == "user"]
        pages = [entry["text"] for entry in feedback if isinstance(entry, dict)]
        self.assertEqual(pages, ["b" * 4000, source[8000:], "c" * 3999 + "?"])
        self.assertIn("offset=4000", feedback[0])

    def test_failed_searches_and_empty_pages_do_not_loop(self):
        read = {"action": "read", "file": "src.py"}
        result, chat = self.run_turn([
            ({**read, "find": "missing"}, 3), ({**read, "offset": 12000}, 3),
            ({**read, "offset": -1}, 3), ({"action": "finish", "text": "Not found."}, 3),
        ], files={"src.py": "a" * 12000})
        self.assertIn("已结束工具调用", chat.call_args.args[0][0]["content"])
        self.assertEqual(result["result"]["text"], "Not found.")
        self.assertFalse(any(e["event"] == "读取文件" for e in result["events"]))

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
