import io
import json
from unittest import TestCase
from unittest.mock import MagicMock, Mock, call, patch
from urllib.error import HTTPError

from backend import student_runner as runner


class StudentRunnerTests(TestCase):
    def setUp(self):
        self.image = "course-runner:5"
        self.ticket = {"id": "task-1", "nonce": "lease-1"}
        self.task = {
            **self.ticket, "runtime": "python", "seconds": 10, "memory": 256,
            "project": {"main.py": "print('hello')"}, "instruction": {"action": "command"},
        }
        self.enterContext(patch("builtins.print"))

    def docker_process(self, output, code=0):
        self.enterContext(patch.object(runner.shutil, "which", return_value="docker"))
        self.start = self.enterContext(patch.object(runner.subprocess, "Popen"))
        proc = self.start.return_value
        proc.stdin = MagicMock()
        proc.stdout = io.BytesIO(output)
        proc.poll.return_value = proc.returncode = code
        return proc

    def test_upstream_task_sends_only_execution_fields_and_caps_resources(self):
        proc = self.docker_process(b"CODELAB-UPSTREAM-READY/5\nok\n")
        task = {**self.task, "problem_id": "course-project", "seconds": 300, "memory": 4096}
        outcome = runner.execute(self.image, task)
        self.assertEqual(outcome, {"code": 0, "output": "ok", "timed_out": False})
        envelope = json.loads(proc.stdin.write.call_args.args[0])
        self.assertEqual(envelope, {k: task[k] for k in ("project", "runtime", "instruction", "problem_id")})
        argv = self.start.call_args.args[0]
        for flag in ("--network=none", "--read-only", "--cap-drop=ALL", "--memory=1024m", "--pull=never"):
            self.assertIn(flag, argv)
        start = argv.index(self.image) + 1
        self.assertEqual(argv[start:start + 3], ["-k", "2", "120"])

    def test_stale_image_handshake_cannot_be_reported_as_a_student_failure(self):
        self.docker_process(b"CODELAB-RUNNER-READY/2\nfailed", code=1)
        with self.assertRaises(runner.RunnerUnavailable):
            runner.execute(self.image, {**self.task, "problem_id": "course-project"})

    def test_timeout_and_truncation_are_preserved_in_feedback(self):
        self.docker_process(b"CODELAB-RUNNER-READY/2\n" + b"x" * 40000, code=124)
        result = runner.execute(self.image, self.task)
        self.assertTrue(result["timed_out"])
        self.assertEqual(result["code"], 124)
        self.assertLess(len(result["output"]), 32768)
        self.assertTrue(result["output"].endswith("[输出已截断]"))

    def test_cancel_during_execution_removes_the_same_container(self):
        proc = self.docker_process(b"")
        proc.poll.return_value = None
        checkpoint = Mock(side_effect=[None, runner.Interrupted()])
        with patch.object(runner.subprocess, "run") as remove:
            with self.assertRaises(runner.Interrupted):
                runner.execute(self.image, self.task, checkpoint)
        argv = self.start.call_args.args[0]
        container = argv[argv.index("--name") + 1]
        proc.kill.assert_called_once()
        proc.wait.assert_called_once()
        self.assertEqual(remove.call_args.args[0], ["docker", "rm", "-f", container])

    def test_heartbeat_cancels_work_without_posting_a_late_result(self):
        client = Mock()
        client.post.side_effect = [{"task": self.task}, {"active": False}, KeyboardInterrupt()]
        with patch.object(runner.time, "monotonic", side_effect=[0, 4]), \
             patch.object(runner, "execute", side_effect=lambda image, task, checkpoint: checkpoint()):
            with self.assertRaises(KeyboardInterrupt):
                runner.serve(client, self.image)
        self.assertEqual(client.post.call_args_list, [
            call("poll", {}), call("poll", {"busy": self.ticket}), call("poll", {}),
        ])

    def test_long_running_task_renews_lease_and_posts_one_result(self):
        client = Mock()
        client.post.side_effect = [
            {"task": self.task}, {"active": True}, {"active": True}, {}, KeyboardInterrupt(),
        ]
        outcome = {"code": 1, "output": "assertion failed", "timed_out": False}

        def execute(image, task, checkpoint):
            for _ in range(4):
                checkpoint()
            return outcome

        with patch.object(runner.time, "monotonic", side_effect=[0, 1, 3, 3, 4, 6, 6]), \
             patch.object(runner, "execute", side_effect=execute):
            with self.assertRaises(KeyboardInterrupt):
                runner.serve(client, self.image)
        heartbeat = call("poll", {"busy": self.ticket})
        self.assertEqual(client.post.call_args_list, [
            call("poll", {}), heartbeat, heartbeat, call("result", {**self.ticket, **outcome}), call("poll", {}),
        ])

    def test_unsupported_task_reports_error_without_starting_docker(self):
        client = Mock()
        task = {**self.task, "instruction": {"action": "grade"}}
        client.post.side_effect = [{"task": task}, {}, KeyboardInterrupt()]
        with patch.object(runner, "execute") as execute, self.assertRaises(KeyboardInterrupt):
            runner.serve(client, self.image)
        execute.assert_not_called()
        endpoint, result = client.post.call_args_list[1].args
        self.assertEqual(endpoint, "result")
        self.assertIn("不支持", result["error"])
        self.assertEqual(result, {**self.ticket, "error": result["error"]})

    def test_revoked_connection_stops_polling(self):
        for code in (401, 403):
            with self.subTest(code=code):
                client = Mock()
                client.post.side_effect = HTTPError("https://class.invalid", code, "denied", {}, None)
                with self.assertRaisesRegex(ValueError, "凭证已失效"):
                    runner.serve(client, self.image)
                client.post.assert_called_once_with("poll", {})
