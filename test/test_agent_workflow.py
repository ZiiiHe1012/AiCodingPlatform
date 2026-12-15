from concurrent.futures import ThreadPoolExecutor
import json
from unittest.mock import patch

from backend import evaluation, model_client
from test.support import ApiTestCase


class AgentWorkflowTests(ApiTestCase):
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
