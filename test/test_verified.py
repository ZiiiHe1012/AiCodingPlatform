import json
import unittest
from unittest.mock import patch

from flask import Flask

from backend import curriculum, exams, grading
from backend.sandbox import ServiceFault


class VerifiedGradingTests(unittest.TestCase):
    def setUp(self):
        self.plan = {"runner": "pytest", "files": ["test_task.py"],
                     "FAIL_TO_PASS": ["repair_a", "repair_b"],
                     "PASS_TO_PASS": ["keep_a", "keep_b", "keep_c"]}
        self.problem = {"files": {"a.py": "original"}, "id": "E1015", "weights": [35, 15, 10, 15, 10, 15]}
        self.private = {"cases.json": json.dumps(self.plan)}

    def test_catalog_uses_named_repair_and_regression_tests(self):
        for problem, private, _ in curriculum.projects():
            with self.subTest(instance=problem["benchmark"]["instanceId"]):
                cases = json.loads(private["cases.json"])
                self.assertIsInstance(cases, dict)
                self.assertEqual(grading.parse_private_tests(private, upstream=True), cases)
                repairs, regressions = cases["FAIL_TO_PASS"], cases["PASS_TO_PASS"]
                self.assertTrue(repairs and regressions)
                self.assertEqual(len(set(repairs + regressions)), len(repairs) + len(regressions))

    def test_partial_credit_is_per_test_and_private_names_do_not_escape(self):
        result = {"FAIL_TO_PASS": "PF", "PASS_TO_PASS": "PPF"}
        run = {"code": 0, "output": json.dumps(result), "timed_out": False}
        initial = {**run, "output": json.dumps({"FAIL_TO_PASS": "FF", "PASS_TO_PASS": "PPP"})}
        with patch.object(grading, "sandbox", side_effect=[initial, run]) as sandbox:
            rows = grading.objective_scores({"a.py": "candidate"}, self.problem, self.private, lambda: None)
        self.assertEqual([call.args[0]["a.py"] for call in sandbox.call_args_list], ["original", "candidate"])
        self.assertEqual([d["score"] for d in rows], [50, 66.67])
        self.assertEqual([d["passed"] for d in rows], [1, 2])
        for name in self.plan["FAIL_TO_PASS"] + self.plan["PASS_TO_PASS"]:
            self.assertNotIn(name, str(rows))

    def test_only_original_timeout_is_retryable(self):
        with patch.object(grading, "sandbox", return_value={"timed_out": True}):
            with self.assertRaises(grading.TransientServiceFault):
                grading.objective_scores({}, self.problem, self.private, lambda: None)
            with self.assertRaises(ServiceFault) as failure:
                grading.verified_outcomes({}, self.problem, self.plan, lambda: None)
            self.assertNotIsInstance(failure.exception, grading.TransientServiceFault)

    def test_timeout_or_incomplete_collection_is_not_a_student_failure(self):
        for code, timed_out, statuses in [(124, True, "PPP"), (2, False, "PPP"), (0, False, "PP"),
                                          (0, False, "PMP"), (0, False, "PEP"), (0, False, "PSP")]:
            result = {"FAIL_TO_PASS": "PP", "PASS_TO_PASS": statuses}
            run = {"code": code, "output": json.dumps(result), "timed_out": timed_out}
            initial = {"code": 0, "timed_out": False, "output": json.dumps({"FAIL_TO_PASS": "FF", "PASS_TO_PASS": "PPP"})}
            with self.subTest(run=run), patch.object(grading, "sandbox", side_effect=[initial, run]):
                with self.assertRaises(ServiceFault):
                    grading.objective_scores({}, self.problem, self.private, lambda: None)

    def test_reuse_requires_two_stable_baselines_and_a_matching_image(self):
        output = {"code": 0, "timed_out": False, "output": json.dumps(
            {"FAIL_TO_PASS": "FF", "PASS_TO_PASS": "PPP"})}
        with (Flask(__name__).app_context(), patch.object(grading, "grading_image", return_value="one") as image,
              patch.object(grading, "sandbox", return_value=output) as run):
            for i in range(3):
                grading.objective_scores({"a.py": str(i)}, self.problem, self.private, lambda: None)
            self.assertEqual([call.args[0]["a.py"] for call in run.call_args_list],
                             ["original", "0", "original", "1", "2"])
            image.return_value = "two"
            grading.objective_scores({}, self.problem, self.private, lambda: None)
            self.assertEqual(run.call_args_list[-2].args[0], self.problem["files"])
            self.assertEqual(run.call_args.kwargs["image"], "two")

    def test_already_green_repairs_are_regressions_and_skips_never_pass(self):
        before = {"FAIL_TO_PASS": {"fix": "F", "green": "P"}, "PASS_TO_PASS": {"keep": "P", "optional": "S"}}
        after = {"FAIL_TO_PASS": {"fix": "P", "green": "F"}, "PASS_TO_PASS": {"keep": "P", "optional": "S"}}
        repair, regression = grading.transition_scores(before, after, self.problem["weights"])
        self.assertEqual((repair["passed"], repair["total"]), (1, 1))
        self.assertEqual((regression["passed"], regression["total"], regression["skipped"]), (1, 2, 1))

    def test_search_event_survives_draft_roundtrip_without_search_text(self):
        turn = {"role": "assistant", "text": "已定位", "activity": {
            "status": "done", "steps": [{"kind": "searched", "detail": "private text"}]}}
        saved = exams.history([turn], draft=True)
        self.assertEqual(saved[0]["activity"]["steps"], [{"kind": "searched"}])
