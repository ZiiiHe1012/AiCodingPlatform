import copy
import unittest
from history import page


class PagingTests(unittest.TestCase):
    def test_distinct_timestamps(self):
        rows = [{"created": 1, "id": "a"}, {"created": 2, "id": "b"}]
        self.assertEqual(page(rows, [1, "a"], 2), {"items": rows[1:], "next_cursor": None})

    def test_same_timestamp_across_pages(self):
        rows = [{"created": 1, "id": "c"}, {"created": 1, "id": "a"}, {"created": 1, "id": "b"}]
        before = copy.deepcopy(rows)
        first = page(rows, None, 2)
        self.assertEqual(first["next_cursor"], [1, "b"])
        self.assertEqual(page(rows, first["next_cursor"], 2)["items"], [rows[0]])
        self.assertEqual(rows, before)

    def test_deleted_cursor_is_a_boundary(self):
        rows = [{"created": 3, "id": "a"}, {"created": 3, "id": "c"}]
        self.assertEqual(page(rows, [3, "b"], 1), {"items": [rows[1]], "next_cursor": None})
