import csv
from io import StringIO
from unittest.mock import patch

from backend import assessments, grading
from backend.core import db, digest, obj
from test.support import ApiTestCase


class ResultTests(ApiTestCase):

    def test_compact_submissions_keep_the_original_and_restore_deletions(self):
        client, _ = self.student("snapshot_reader")
        problem = self.request(client, "GET", "/problems/E1002")
        project = {**problem["files"], "new.py": "answer"}
        del project[next(iter(problem["files"]))]
        for key in ("one", "two"):
            result = self.request(client, "POST", "/submissions", status=202,
                                  headers={"Idempotency-Key": key, "Prefer": "return=minimal"},
                                  data={"problem_version_id": "E1002", "files": project, "codeSha256": "ignored"})
            self.assertNotIn("files", result)
        path = "/submissions/" + result["id"]
        self.assertEqual(self.request(client, "GET", path + "?view=summary"), result)
        data = self.request(client, "GET", path)
        self.assertEqual(data["files"], project)
        self.assertEqual(data["problemSnapshot"]["files"], problem["files"])
        self.assertEqual(data["provenance"]["code_sha256"], digest(obj(project)))
        with self.app.app_context():
            self.assertEqual(db().execute("SELECT count(*) FROM submission_templates").fetchone()[0], 1)
            legacy = {"files": project, "problemSnapshot": problem}
            self.assertEqual(assessments.unpack(obj(legacy)), legacy)
        all_rows = self.request(client, "GET", "/submissions?view=summary")
        for page in (1, 2, 3):
            self.assertEqual(self.request(client, "GET", f"/submissions?view=summary&page_size=1&page={page}"),
                             {"total": 2, "items": all_rows[page-1:page]})
        overview = self.request(client, "GET", "/submissions?view=activity")
        self.assertEqual(overview["recent"], all_rows[:1])
        self.assertEqual(len(overview["practice"]), 2)
        self.assertIsNone(overview["best"])

    def test_explanation_citations_require_exact_lines_and_nonempty_reasons(self):
        sources = {"D6": {None: {7: "运行两组边界测试"}}}
        mark = {"reason": "说明了验证方法", "line": 7, "quote": "边界测试", "score": 75}
        citation = grading._evidence("D6", "analysis", mark, sources)
        self.assertEqual(citation["source"], "explanation")
        for invalid in ({"line": True}, {"quote": "其他内容"}, {"reason": " "}, {"quote": ""}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                grading._evidence("D6", "analysis", {**mark, **invalid}, sources)

    def open_paper(self):
        self.reader, self.uid = self.student("result_reader")
        room = self.request(self.teacher, "POST", "/classes", data={"name": "公开赛"}, status=201)
        self.request(self.reader, "POST", "/classes/join", data={"code": room["code"]})
        exam = self.request(self.teacher, "POST", "/exams", status=201, data={
            "title": "=测验", "classId": room["id"], "durationMinutes": 60, "leaderboard": True,
            "publicLeaderboard": True, "problemIds": ["E1002@v2.0", "E1001"], "weights": [35, 65],
        })
        self.path = "/exams/" + exam["id"]
        published = self.request(self.teacher, "POST", self.path + "/publish", data={})
        return published["end"]

    def test_csv_escapes_formula_prefixes_and_keeps_unsubmitted_grades_blank(self):
        self.open_paper()
        self.request(self.reader, "PATCH", "/users/me", data={"nickname": "+学员,甲"})
        path = self.path + "/grades"
        self.request(self.reader, "POST", path + "/exports", status=403)
        self.request(self.teacher, "GET", path + "?page_size=101", status=422)
        url = self.request(self.teacher, "POST", path + "/exports")["download_url"]
        response = self.teacher.get(url)
        self.assertEqual(response.mimetype, "text/csv")
        header, row = csv.reader(StringIO(response.data.decode("utf-8-sig")))
        self.assertEqual(row[:4], ["'=测验", self.uid, "'+学员,甲", "未交卷"])
        self.assertEqual(row[4:], [""] * 7)
        self.assertEqual(len(row), len(header))

    def test_grade_pages_preserve_the_whole_roster_and_order(self):
        self.open_paper()
        with self.app.app_context():
            db().execute("INSERT INTO participants VALUES(?, 'builtin-teacher')", (self.path.split("/")[-1],))
            db().commit()
        path = self.path + "/grades"
        all_rows = self.request(self.teacher, "GET", path)["items"]
        pages = [self.request(self.teacher, "GET", f"{path}?page_size=1&page={i}") for i in (1, 2, 3)]
        self.assertEqual([row["total"] for row in pages], [2, 2, 2])
        self.assertEqual([p["items"] for p in pages], [all_rows[:1], all_rows[1:], []])

    def test_unequal_weights_follow_problem_ids_instead_of_snapshot_order(self):
        self.open_paper()
        lease = self.request(self.reader, "POST", self.path + "/sessions", data={"client_id": "writer"})
        headers = {"X-Exam-Session": lease["session_id"]}
        self.request(self.reader, "PUT", f"/drafts/{self.uid}:{self.path.split('/')[-1]}:E1002",
                     headers=headers, data={"version": 0, "activeFile": "a.py", "files": {"a.py": "pass"}})
        sheet = self.request(self.reader, "POST", self.path + "/answer-sheet", status=201, headers=headers)
        with self.app.app_context():
            db().execute("UPDATE submissions SET scores=?, status='COMPLETED' WHERE id=?",
                         ("[80,80,80,80,80,80]", sheet["submissions"]["E1002"]))
            db().commit()
        grade, = self.request(self.teacher, "GET", self.path + "/grades")["items"]
        self.assertEqual(grade["score"], 28)
        self.assertIsNone(self.request(self.reader, "GET", "/submissions?view=activity")["best"])
        path = "/submissions/" + sheet["submissions"]["E1002"] + "?view=summary"
        self.assertIsNone(self.request(self.reader, "GET", path)["scores"])
        self.assertEqual(grade["dimensions"], [28] * 6)

    def test_freeze_preserves_ties_and_public_view_omits_names(self):
        deadline = self.open_paper()
        board = self.path + "/leaderboard"
        self.request(self.reader, "GET", board, status=403)
        scores = [{"user_id": uid, "nickname": name, "score": score, "dimensions": [70], "status": "已评分"}
                  for uid, name, score in ((self.uid, "甲", 90), ("second", "乙", 90), ("third", "丙", 70))]
        with patch("backend.assessments.now", return_value=deadline), \
                patch.object(assessments, "rows_for", return_value=scores):
            self.request(self.teacher, "POST", self.path + "/grades/publish", data={})
            self.request(self.teacher, "PUT", board + "/freeze", data={"frozen": 1}, status=422)
            for _ in range(2):
                self.request(self.teacher, "PUT", board + "/freeze", data={"frozen": True})
            internal = self.request(self.reader, "GET", board)
            self.assertTrue(internal["frozen"])
            self.assertEqual([entry["rank"] for entry in internal["entries"]], [1, 1, 3])
            public = "/leaderboards/public/" + self.path.split("/")[-1]
            entries = self.request(self.reader, "GET", public)["entries"]
            self.assertEqual(sum(entry["mine"] for entry in entries), 1)
            self.assertTrue(all("nickname" not in entry and "user_id" not in entry for entry in entries))
            self.request(self.teacher, "PUT", board + "/freeze", data={"frozen": False})
            self.assertFalse(self.request(self.reader, "GET", board)["frozen"])

    def test_review_requests_are_unique_per_grade_version_and_keep_previous_scores(self):
        reader, _ = self.student("review_reader")
        admin = self.login_builtin("builtin-admin")
        submission = self.request(reader, "POST", "/submissions", status=202,
                                  headers={"Idempotency-Key": "review"},
                                  data={"problem_version_id": "E1002", "files": {"a.py": "pass"}})
        path = "/submissions/" + submission["id"]
        with self.app.app_context():
            db().execute("UPDATE submissions SET status='PENDING_REVIEW' WHERE id=?", (submission["id"],))
            db().commit()
        change = {"grade_version": submission["version"], "dimensions": [60] * 6, "reason": "人工初评"}
        self.request(reader, "POST", path + "/adjustments", data=change, status=403)
        first = self.request(admin, "POST", path + "/adjustments", data=change)
        reason = {"reason": "请复核边界用例"}
        for status in (201, 409):
            self.request(reader, "POST", path + "/reviews", data=reason, status=status)
        self.request(admin, "POST", path + "/adjustments", data=change, status=409)
        updated = self.request(admin, "POST", path + "/adjustments",
                               data={**change, "grade_version": first["version"], "dimensions": [80] * 6})
        self.assertEqual(updated["adjustment"]["oldScores"], [60] * 6)
        self.assertIsNone(updated["review"])
        self.request(reader, "POST", path + "/reviews", data=reason, status=201)
