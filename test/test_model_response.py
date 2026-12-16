import json
import unittest

from backend.model_client import parse_answer


class ModelResponseTests(unittest.TestCase):
    def test_fenced_and_plain_objects_preserve_the_file_exactly(self):
        value = {"action": "write", "file": "src/index.ts", "content": "export const value = {a:{}}\n"}
        text = json.dumps(value)
        for sample in (text, "\n```json\n" + text + "\n```", text + "}"):
            with self.subTest(sample=sample):
                self.assertEqual(parse_answer(sample), value)

    def test_finish_after_write_waits_for_actual_tool_feedback(self):
        change = {"action": "edit", "file": "app.py", "before": "False", "after": "True"}
        extra = {"action": "finish", "text": "already tested"}
        self.assertEqual(parse_answer(json.dumps(change) + "\n\n" + json.dumps(extra)), change)

    def test_only_first_complete_read_can_survive_a_batched_or_cut_response(self):
        read = {"action": "read", "file": "query.py", "find": "def combine("}
        prefix = json.dumps(read)
        self.assertEqual(parse_answer(prefix + "\n" + prefix), read)
        self.assertEqual(parse_answer(prefix + '{"action":"rea', truncated=True), read)
        with self.assertRaises(ValueError):
            parse_answer('{"action":"read","file":', truncated=True)
        for unsafe in ('{"action":"edit"}', '{"action":"write"}', '{"action":"test"}',
                       '{"action":"finish","text":"ok"}', '{"dimensions":[]}'):
            with self.assertRaises(ValueError):
                parse_answer(unsafe + prefix, truncated=True)

    def test_malformed_grades_multiple_actions_and_partial_objects_are_rejected(self):
        for raw in ('{"dimensions": []}}', '{"action":"edit"} {"action":"test"}',
                    '{"action":"write"} {"action":"finish","text":"ok"} {"action":"read"}',
                    '{"action":"write"} trailing prose', '{"action":"write","file":',
                    '[]', 'null', '', 42, None):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                parse_answer(raw)
