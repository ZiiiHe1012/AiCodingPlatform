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
