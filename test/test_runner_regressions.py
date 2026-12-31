from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Barrier
from unittest import TestCase
from unittest.mock import Mock, patch

from backend import sandbox, student_runner


class ContainerStartupTests(TestCase):
    task = {"instruction": {"action": "command"}, "seconds": 3, "memory": 128,
            "project": {"main.py": "pass"}, "runtime": "python"}

    def test_overlapping_launches_use_distinct_container_names(self):
        launching = Barrier(2, timeout=10)

        def process(*args, **kwargs):
            launching.wait()
            return Mock(stdin=BytesIO(), stdout=BytesIO(b"CODELAB-RUNNER-READY/2\nok"),
                        returncode=0, **{"poll.return_value": 0})

        with patch.object(student_runner.shutil, "which", return_value="docker"), \
                patch.object(student_runner.subprocess, "Popen", side_effect=process) as start:
            with ThreadPoolExecutor(max_workers=2) as pool:
                runs = [pool.submit(student_runner.execute, "runner:6", self.task) for _ in range(2)]
                self.assertEqual([job.result()["output"] for job in runs], ["ok", "ok"])
        commands = [call.args[0] for call in start.call_args_list]
        names = [cmd[cmd.index("--name") + 1] for cmd in commands]
        self.assertNotEqual(names[0], names[1])

    def test_missing_docker_and_failed_start_are_distinct_from_student_failures(self):
        with patch.object(student_runner.shutil, "which", return_value=None):
            with self.assertRaisesRegex(sandbox.RunnerUnavailable, "找不到 Docker"):
                student_runner.execute("runner:6", self.task)
        with patch.object(student_runner.shutil, "which", return_value="docker"), \
                patch.object(student_runner.subprocess, "Popen", side_effect=OSError):
            with self.assertRaisesRegex(sandbox.RunnerUnavailable, "未能启动 Docker"):
                student_runner.execute("runner:6", self.task)
