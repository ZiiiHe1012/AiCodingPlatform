from unittest import TestCase
from unittest.mock import patch

from backend import grading
from backend.sandbox import ServiceFault


class ScoringTransitions(TestCase):

    def test_initially_passing_repairs_move_to_regressions_and_shared_skips_are_excluded(self):
        before = {"FAIL_TO_PASS": {"a": "F", "b": "P", "c": "S"}, "PASS_TO_PASS": {"d": "P"}}
        after = {"FAIL_TO_PASS": {"a": "P", "b": "F", "c": "S"}, "PASS_TO_PASS": {"d": "P"}}
        repair, regression = grading.transition_scores(before, after, [35, 15])
        self.assertEqual((repair["score"], repair["total"], repair["skipped"]), (100, 1, 1))
        self.assertEqual((regression["score"], regression["total"]), (50, 2))
        after["FAIL_TO_PASS"]["c"] = "P"
        with self.assertRaises(ServiceFault):
            grading.transition_scores(before, after, [35, 15])

    def test_uncollected_or_malformed_results_cannot_be_treated_as_failed_submissions(self):
        plan = {"FAIL_TO_PASS": ["a"], "PASS_TO_PASS": ["b"]}
        with patch("backend.grading.sandbox") as execute:
            for output in ("not json", "[]", '{"FAIL_TO_PASS":"P","PASS_TO_PASS":"?"}'):
                execute.return_value = {"code": 0, "timed_out": False, "output": output}
                with self.subTest(output=output), self.assertRaises(ServiceFault):
                    grading.verified_outcomes({}, {}, plan, lambda: None)
