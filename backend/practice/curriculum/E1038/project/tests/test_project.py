import copy
import unittest
from windows import merge


class WindowTests(unittest.TestCase):
    def test_overlap_and_containment(self):
        self.assertEqual(merge([[1, 5], [2, 3], [4, 8]]), [[1, 8]])

    def test_adjacent_windows_remain_separate(self):
        self.assertEqual(merge([[1, 3], [3, 5]]), [[1, 3], [3, 5]])

    def test_input_remains_unchanged(self):
        data = [[6, 8], [1, 3]]
        before = copy.deepcopy(data)
        self.assertEqual(merge(data), [[1, 3], [6, 8]])
        self.assertEqual(data, before)
