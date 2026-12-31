import json
import unittest
from unittest.mock import patch

from werkzeug.exceptions import UnprocessableEntity

from backend import assessments, curriculum, exams, grading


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
    def test_practice_cases_are_distinct_and_preserve_weighted_scores(self):
        projects = json.loads((curriculum.PRACTICE / "catalog_seed.json").read_text(encoding="utf-8"))
        by_id = {p["id"]: p for p in projects}
        for number in range(1001, 1013):
            problem = by_id[f"E{number}"]
            with self.subTest(problem=problem["id"]):
                cases = grading.builtin_cases(problem)
                probes = {json.dumps(probe, sort_keys=True) for _, probe, _ in cases}
                self.assertEqual(len(probes), len(cases))
                self.assertEqual(problem["weights"], [40, 15, 15, 10, 10, 10])
                for dimension in ("D1", "D2"):
                    self.assertGreaterEqual(sum(d == dimension for d, _, _ in cases), 3)
                runs = [{"code": 0, "output": json.dumps(expected)} for _, _, expected in cases]
                with patch.object(grading, "sandbox", side_effect=runs):
                    rows = grading.objective_scores({}, problem, {}, lambda: None)
                self.assertEqual([(r["id"], r["score"], r["weight"]) for r in rows],
                                 [("D1", 100, 40), ("D2", 100, 15)])

    def test_retry_limit_and_partial_credit(self):
        projects = json.loads((curriculum.PRACTICE / "catalog_seed.json").read_text(encoding="utf-8"))
        problem = next(p for p in projects if p["id"] == "E1010")

        def retry_get_only_on_503(project, probe, problem, checkpoint):
            request = probe["input"]
            for calls, response in enumerate(request["responses"], 1):
                if request["method"] != "GET" or response != 503 or calls == 3:
                    break
            return {"code": 0, "output": json.dumps([200 if response == 200 else None, calls])}

        with patch.object(grading, "sandbox", side_effect=retry_get_only_on_503):
            rows = grading.objective_scores({}, problem, {}, lambda: None)
        self.assertEqual([r["score"] for r in rows], [50, 100])
        self.assertEqual(assessments.weighted([50, 100, 100, 100, 100, 100], problem["weights"]), 80)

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


    def test_each_group_counts_once_and_timeout_cannot_pass(self):
        cases = [{"dimension": dim, "module": "main", "function": "check", "expected": True}
                 for dim in ("D1", "D1", "D1", "D2")]
        runs = [{"code": 0, "output": "true", "timed_out": expired} for expired in [False, False, True, True]]
        with patch.object(grading, "sandbox", side_effect=runs):
            rows = grading.objective_scores({}, {"weights": [40, 15, 15, 10, 10, 10]},
                                            {"cases.json": json.dumps(cases)}, lambda: None)
        self.assertEqual([row["score"] for row in rows], [66.67, 0])


class RubricTests(unittest.TestCase):
    def setUp(self):
        self.weights = [40, 15, 15, 10, 10, 10]
        self.files = {"main.py": "def double(n):\n    return 2 * n\n",
                      "tests/test_more.py": "assert double(0) == 0"}
        self.snapshot = {"problemSnapshot": {"id": "E1002", "weights": self.weights,
                         "files": {"main.py": "def double(n):\n    return n\n"}},
                         "files": self.files, "explanation": "用零值复测，预期与实测均为零。"}
        self.rows = []
        for dim, criteria in (
            ("D3", ("clarity", "structure", "maintenance")),
            ("D4", ("interfaces", "state", "efficiency")),
            ("D5", ("behavior", "boundaries", "assertions")),
            ("D6", ("diagnosis", "tradeoffs", "verification")),
        ):
            ref = {"file": "main.py", "line": 2, "quote": "return 2 * n"}
            if dim == "D5":
                ref = {"file": "tests/test_more.py", "line": 1, "quote": "assert double(0)"}
            if dim == "D6":
                ref = {"line": 1, "quote": "用零值复测"}
            self.rows.append({"id": dim, "score": 100, "suggestion": "增加负数用例。",
                              "criteria": {key: {**ref, "score": score, "reason": f"尚需验证 {key}。"}
                                           for key, score in zip(criteria, (75, 50, 25))}})

    def review(self):
        with patch.object(grading.model_client, "chat", return_value=({"dimensions": self.rows}, 100)) as chat:
            self.chat = chat
            return grading.review_project(self.snapshot, [], [], lambda: None, "test", "grade")

    def test_server_scores_criteria_even_if_the_model_claims_full_marks(self):
        result = self.review()
        self.assertEqual([r["score"] for r in result], [50, 53.75, 47.5, 50])
        self.assertEqual(result[3]["evidence"][0]["source"], "explanation")
        self.assertEqual(result[2]["evidence"][2]["criterion"], "assertions")
        self.assertEqual([sum(c["weight"] for c in row["criteria"]) for row in result], [100] * 4)

    def test_invalid_or_missing_criterion_does_not_fall_back_to_dimension_score(self):
        row = self.rows[0]
        marks = row["criteria"]
        for invalid in (None, {}, {"clarity": 100}, dict.fromkeys(marks, 100),
                        {**marks, "clarity": {**marks["clarity"], "score": 85}},
                        {**marks, "clarity": {**marks["clarity"], "reason": " "}}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                row["criteria"] = invalid
                self.review()
            self.assertEqual(self.chat.call_count, 3)

    def test_evidence_must_quote_the_referenced_line(self):
        self.rows[0]["criteria"]["clarity"]["quote"] = "return 42"
        with self.assertRaisesRegex(ValueError, "clarity"):
            self.review()

    def test_rejects_template_lines_and_cross_dimension_evidence(self):
        for index, key, invalid in [
                (0, "clarity", {"line": 1, "quote": "def double(n):"}),
                (1, "state", {"line": True}),
                (2, "assertions", {"file": "main.py", "line": 2, "quote": "return 2 * n"}),
                (3, "tradeoffs", {"file": "main.py", "line": 2, "quote": "return 2 * n"}),
                (3, "verification", {"quote": "pytest passed"})]:
            with self.subTest(dim=index, key=key), patch.dict(self.rows[index]["criteria"][key], invalid):
                with self.assertRaisesRegex(ValueError, key):
                    self.review()

    def test_one_generic_comment_cannot_justify_every_criterion(self):
        self.rows[1]["criteria"]["interfaces"] = self.rows[0]["criteria"]["clarity"]
        with self.assertRaisesRegex(ValueError, "D4.interfaces"):
            self.review()

    def test_template_tests_and_absent_notes_cannot_earn_points(self):
        self.snapshot["problemSnapshot"]["files"]["tests/test_more.py"] = self.files["tests/test_more.py"]
        self.snapshot["explanation"] = ""
        for row in self.rows[2:]:
            with self.assertRaisesRegex(ValueError, row["id"]):
                self.review()
            row["criteria"] = {key: {"score": 0, "reason": "未提供相应作答"} for key in row["criteria"]}
        result = self.review()
        self.assertEqual([r["score"] for r in result[2:]], [0, 0])
        self.assertEqual(json.loads(self.chat.call_args.args[0][1]["content"])["test_files"], [])

    def test_analysis_deliverable_counts_as_reasoning_not_implementation(self):
        self.files["ANALYSIS.md"] = "用零值复测，预期与实测均为零。"
        self.snapshot["explanation"] = ""
        for mark in self.rows[3]["criteria"].values():
            mark["file"] = "ANALYSIS.md"
        self.assertEqual(self.review()[3]["evidence"][0]["file"], "ANALYSIS.md")
        self.rows[0]["criteria"]["clarity"].update(file="ANALYSIS.md", line=1, quote="用零值复测")
        with self.assertRaisesRegex(ValueError, "clarity"):
            self.review()

    def test_repeated_unverifiable_claim_is_sent_to_review_not_auto_scored(self):
        invalid = {"score": 100, "reason": "声称已有完整的回归验证", "file": "main.py",
                   "line": 2, "quote": "return 2 * n"}
        self.rows[2]["criteria"]["assertions"] = invalid
        with self.assertRaisesRegex(ValueError, "D5.assertions"):
            self.review()
        self.assertEqual(self.chat.call_count, 3)

    def test_large_upstream_review_preserves_line_numbers_and_deleted_lines(self):
        prefix = "".join(f"item_{i} = {i}\n" for i in range(14000))
        initial = {"main.py": prefix + "return 1\nobsolete = 3\n", "other.py": prefix}
        self.snapshot["problemSnapshot"].update(id="E1026", files=initial)
        self.files.update({"main.py": prefix + "return 2 * n\n", "other.py": prefix})
        for row in self.rows[:2]:
            for mark in row["criteria"].values():
                mark["line"] = 14001
        self.review()
        prompt = json.loads(self.chat.call_args.args[0][1]["content"])
        self.assertNotIn("other.py", prompt["files"])
        self.assertIn("14001 | return 2 * n", prompt["files"]["main.py"])
        self.assertIn("obsolete = 3", prompt["baseline_for_changed_or_deleted_files"]["main.py"])
        self.assertIn("assert double(0)", prompt["files"]["tests/test_more.py"])
        self.assertLess(len(prompt["files"]["main.py"]), 1000)
        self.rows[0]["criteria"]["clarity"].update(line=1, quote="item_0")
        with self.assertRaisesRegex(ValueError, "clarity"):
            self.review()

    def test_large_rewrites_are_not_silently_truncated(self):
        snapshot = {"problemSnapshot": {"id": "E1026", "files": {}, "weights": self.weights},
                    "files": {"new.py": "X" * (grading.MAX_CONTEXT_BYTES + 10)}}
        with patch.object(grading.model_client, "chat") as chat, self.assertRaisesRegex(ValueError, "人工评阅"):
            grading.review_project(snapshot, [], [], lambda: None, "test", "grade")
        chat.assert_not_called()
