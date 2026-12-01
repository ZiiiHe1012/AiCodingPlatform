import unittest

from werkzeug.exceptions import UnprocessableEntity

from backend.workspaces import preview_actions


class PreviewActionTests(unittest.TestCase):
    def test_preview_accepts_empty_history_and_replays_25_actions_in_order(self):
        actions = [{"kind": "fill", "index": 0, "value": "字" * 500}]
        actions.extend({"kind": "click", "index": index} for index in range(36, 60))
        self.assertEqual(preview_actions([]), [])
        self.assertEqual(preview_actions(actions), actions)

    def test_preview_rejects_an_invalid_index_an_overlong_input_or_too_many_actions(self):
        for actions in (
            [{"kind": "click", "index": 60}],
            [{"kind": "fill", "index": 0, "value": "字" * 501}],
            [{"kind": "click", "index": 0}] * 26,
        ):
            with self.subTest(actions=actions), self.assertRaises(UnprocessableEntity):
                preview_actions(actions)
