import csv
from io import StringIO
from unittest.mock import patch

from backend import assessments, grading
from backend.core import db
from test.support import ApiTestCase


class ResultTests(ApiTestCase):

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
        self.assertEqual(grade["dimensions"], [28] * 6)
