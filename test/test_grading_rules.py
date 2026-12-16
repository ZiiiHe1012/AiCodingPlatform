import json
import unittest
from unittest.mock import patch

from werkzeug.exceptions import UnprocessableEntity

from backend import assessments, exams, grading


class WeightTests(unittest.TestCase):
    def test_pinned_and_legacy_references_share_the_same_problem_weight(self):
        config = {"problemIds": ["A@v2.0", "B", "A"], "weights": [25, 40, 35]}
        self.assertEqual(exams.problem_weights(config), {"A": 60, "B": 40})

    def test_six_dimension_total_uses_each_percentage(self):
        scores = [100, 80, 60, 40, 20, 0]
        self.assertEqual(assessments.weighted(scores, [40, 20, 15, 15, 5, 5]), 72)

    def test_exam_weights_must_be_positive_and_total_one_hundred(self):
        self.assertEqual(exams.weights([37.5, 62.5], 2), [37.5, 62.5])
        for weights in ([50, 49], [0, 100], [-1, 101], [True, 99], [100]):
            with self.subTest(weights=weights), self.assertRaises(UnprocessableEntity):
                exams.weights(weights, 2)


class ObjectiveScoreTests(unittest.TestCase):
    def test_only_matching_output_with_a_successful_exit_counts(self):
        cases = [{"dimension": dim, "module": "main", "function": "double",
                  "args": [n], "expected": 2 * n}
                 for n, dim in enumerate(("D1", "D1", "D2", "D2"), start=1)]
        outputs = [
            {"code": 0, "output": "2"},
            {"code": 0, "output": "5"},
            {"code": 1, "output": "6"},
            {"code": 0, "output": "no result"},
        ]
        with patch.object(grading, "sandbox", side_effect=outputs):
            rows = grading.objective_scores({}, {"weights": [40, 15, 15, 10, 10, 10]},
                                            {"cases.json": json.dumps(cases)}, lambda: None)
        self.assertEqual([(r["id"], r["score"], r["weight"]) for r in rows],
                         [("D1", 50, 40), ("D2", 0, 15)])


class RubricTests(unittest.TestCase):
    def setUp(self):
        self.project = {"main.py": "def double(n):\n    return 2 * n\n"}
        self.weights = [40, 15, 15, 10, 10, 10]
        self.rows = [{
            "id": dim, "score": 100, "criteria": {first: 75, second: 50},
            "suggestion": "增加零值用例。",
            "evidence": [{"file": "main.py", "line": 2, "quote": "return 2 * n",
                          "description": "返回输入的两倍。"}],
        } for dim, first, second in [
            ("D3", "clarity", "structure"), ("D4", "design", "efficiency"),
            ("D5", "coverage", "assertions"), ("D6", "rationale", "verification"),
        ]]

    def test_server_scores_criteria_even_if_the_model_claims_full_marks(self):
        result = grading.validate_rubric({"dimensions": self.rows}, self.project, self.weights,
                                         require_criteria=True)
        self.assertEqual([(r["id"], r["score"]) for r in result],
                         [("D3", 62.5), ("D4", 65), ("D5", 65), ("D6", 62.5)])

    def test_evidence_must_quote_the_referenced_line(self):
        self.rows[0]["evidence"][0]["line"] = 1
        with self.assertRaises(ValueError):
            grading.validate_rubric({"dimensions": self.rows}, self.project, self.weights,
                                    require_criteria=True)

    def test_large_upstream_review_preserves_line_numbers_and_deleted_lines(self):
        prefix = "".join(f"item_{i} = {i}\n" for i in range(14000))
        before = prefix + "return 1\nobsolete = 3\n"
        after = prefix + "return 2 * n\n"
        initial = {"main.py": before, "other.py": prefix}
        final = {"main.py": after, "other.py": prefix, "tests/test_more.py": "assert double(0) == 0"}
        snapshot = {"problemSnapshot": {"id": "E1026", "files": initial, "weights": self.weights}, "files": final}
        for row in self.rows:
            row["evidence"][0]["line"] = 14001
        with patch.object(grading.model_client, "chat", return_value=({"dimensions": self.rows}, 100)) as chat:
            scored = grading.review_project(snapshot, [], [], lambda: None, "test", "grade")
        self.assertEqual(len(scored), 4)
        prompt = json.loads(chat.call_args.args[0][1]["content"])
        self.assertNotIn("other.py", prompt["files"])
        self.assertIn("14001 | return 2 * n", prompt["files"]["main.py"])
        self.assertIn("obsolete = 3", prompt["baseline_for_changed_or_deleted_files"]["main.py"])
        self.assertIn("assert double(0)", prompt["files"]["tests/test_more.py"])
        self.assertLess(len(prompt["files"]["main.py"]), 1000)

    def test_large_rewrites_are_not_silently_truncated(self):
        snapshot = {"problemSnapshot": {"id": "E1026", "files": {}, "weights": self.weights},
                    "files": {"new.py": "X" * (grading.MAX_CONTEXT_BYTES + 10)}}
        with patch.object(grading.model_client, "chat") as chat, self.assertRaisesRegex(ValueError, "人工评阅"):
            grading.review_project(snapshot, [], [], lambda: None, "test", "grade")
        chat.assert_not_called()
