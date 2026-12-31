from unittest import TestCase
from unittest.mock import Mock

from backend.agent_tools import InvalidArguments, Workspace
from backend.sandbox import RunnerUnavailable


class AgentWorkspaceTests(TestCase):
    def workspace(self, strength="high", **rules):
        data = {"rules": {"aiStrength": strength, **rules}, "files": {"a.py": "a = 1\nb = 1\n"}}
        self.run_checks = Mock()
        return Workspace(data, self.run_checks)

    def test_ambiguous_edit_is_ignored_and_undo_removes_suggestion(self):
        work = self.workspace()
        edit = {"file": "a.py", "before": "1", "after": "2"}
        self.assertFalse(work.edit(edit).progress)
        self.assertEqual(work.changes, {})
        work.edit({**edit, "before": "a = 1", "after": "a = 2"})
        self.assertEqual(work.changes, {"a.py": "a = 2\nb = 1\n"})
        work.edit({**edit, "before": "a = 2", "after": "a = 1"})
        self.assertEqual(work.changes, {})

    def test_unavailable_runner_disables_only_the_test_tool(self):
        work = self.workspace()
        self.run_checks.side_effect = RunnerUnavailable("设备离线")
        result = work.tools["test"]({})
        self.assertFalse(result.progress)
        self.assertIn("设备离线", result.value)
        self.assertNotIn("test", work.tools)
        self.assertIn("b = 1", work.tools["read"]({"file": "a.py"}).value["text"])
        self.assertTrue(work.tools["edit"]({"file": "a.py", "before": "b = 1", "after": "b = 2"}).progress)

    def test_current_file_policy_removes_project_execution_at_each_strength(self):
        for level, allowed in (("low", {"read"}), ("medium", {"read", "search", "edit"}),
                               ("high", {"read", "search", "edit", "write"})):
            with self.subTest(level=level):
                work = self.workspace(level, aiContext="当前文件")
                self.assertEqual(set(work.tools), allowed)

    def test_overlapping_reads_merge_and_edits_invalidate_cached_observations(self):
        work = self.workspace(read_size=5)
        work.read({"file": "a.py"})
        work.read({"file": "a.py", "offset": 4})
        self.assertFalse(work.read({"file": "a.py", "offset": 2}).progress)
        with self.assertRaises(InvalidArguments):
            work.read({"file": "a.py", "offset": True})
        work.search({"find": "a ="})
        self.assertFalse(work.search({"find": "a ="}).progress)
        work.edit({"file": "a.py", "before": "a = 1", "after": "a = 9"})
        self.assertTrue(work.search({"find": "a ="}).progress)
        self.assertEqual(work.read({"file": "a.py"}).value["text"], "a = 9")
