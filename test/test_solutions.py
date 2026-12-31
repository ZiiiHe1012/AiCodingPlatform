from datetime import datetime, timedelta, timezone

from backend.core import db, now
from test.support import ApiTestCase
from test.test_catalog_versions import project_data


class SolutionTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.student_client, self.sid = self.student("solution_reader")
        self.room = self.request(self.teacher, "POST", "/classes", data={"name": "项目实践"}, status=201)
        self.request(self.student_client, "POST", "/classes/join", data={"code": self.room["code"]})

    def publish(self, draft):
        for action in ("precheck", "publish"):
            self.request(self.teacher, "POST", f"/problem-versions/{draft['problem_version_id']}/{action}", data={})

    def test_builtin_solutions_are_on_demand_and_have_the_three_reading_sections(self):
        catalog = self.request(self.student_client, "GET", "/problems?view=summary&page_size=100")
        for item in catalog["items"]:
            with self.subTest(project=item["id"]):
                self.assertNotIn("solution", item)
                result = self.request(self.student_client, "GET", f"/problems/{item['id']}/solution")
                for heading in ("解题思路", "关键代码", "易错点"):
                    self.assertIn("## " + heading, result["content"])

    def test_solution_is_versioned_and_separate_from_project_and_private_files(self):
        bank = self.request(self.teacher, "POST", "/banks", status=201, data={
            "name": "课堂练习", "visibility": "class", "class_id": self.room["id"]})
        data = {**project_data(), "bank_id": bank["id"], "solution": "## 解题思路\n先算比例再平移",
                "author_materials": {"private_tests": {}, "reference_files": {"temp.py": "# 私有实现"}}}
        for invalid in (True, [], "a" * 10001):
            self.request(self.teacher, "POST", "/problems", data={**data, "solution": invalid}, status=400)
        p = self.request(self.teacher, "POST", "/problems", data=data, status=201)
        path = "/problems/" + p["id"]
        author = "/problem-versions/" + p["problem_version_id"] + "/author-materials"
        self.assertEqual(self.request(self.teacher, "GET", author)["solution"], data["solution"])
        self.request(self.student_client, "GET", author, status=404)
        self.request(self.student_client, "GET", path + "/solution", status=404)
        self.publish(p)
        for url in (path, "/problems?view=summary"):
            self.assertNotIn("先算比例", str(self.request(self.student_client, "GET", url)))
        result = self.request(self.student_client, "GET", path + "/solution?version=v1.0")
        self.assertEqual(result["content"], data["solution"])
        self.assertNotIn("私有实现", str(result))
        attempt = self.request(self.student_client, "POST", "/submissions", status=202,
                               headers={"Idempotency-Key": "first-practice"},
                               data={"problem_version_id": p["problem_version_id"], "files": p["files"]})
        report = "/submissions/" + attempt["id"] + "/report"
        self.assertTrue(self.request(self.student_client, "GET", report)["can_practice"])
        next_p = self.request(self.teacher, "POST", path + "/versions", data={"solution": "新版讲解"}, status=201)
        self.request(self.student_client, "GET", path + "/solution?version=v2.0", status=404)
        self.publish(next_p)
        previous = self.request(self.student_client, "GET", report)
        self.assertFalse(previous["can_practice"] or previous["has_solution"])
        self.request(self.student_client, "GET", path + "/solution?version=v1.0", status=404)
        self.assertEqual(self.request(self.student_client, "GET", path + "/solution")["content"], "新版讲解")
        self.request(self.teacher, "DELETE", f"/classes/{self.room['id']}/members/{self.sid}")
        self.request(self.student_client, "GET", path + "/solution", status=404)

    def test_personal_paper_keeps_its_original_solution_after_hand_in(self):
        student = self.student_client
        draft = self.request(student, "POST", "/problems", data={**project_data(), "solution": "旧题解"}, status=201)
        for action in ("precheck", "publish"):
            self.request(student, "POST", f"/problem-versions/{draft['problem_version_id']}/{action}", data={})
        start = datetime.now(timezone.utc)
        paper = self.request(student, "POST", "/mock-exams", status=201, data={
            "title": "自测", "problemIds": [draft["id"]], "weights": [100],
            "start": start.isoformat(), "end": (start + timedelta(hours=1)).isoformat()})
        path = "/problems/" + draft["id"]
        url = path + "/solution?exam=" + paper["id"]
        self.request(student, "GET", url, status=403)
        self.request(student, "POST", f"/problem-versions/{draft['problem_version_id']}/unpublish",
                     data={"reason": "准备新版"})
        self.request(student, "GET", path + "/solution", status=404)
        root = "/exams/" + paper["id"]
        lease = self.request(student, "POST", root + "/sessions", data={"client_id": "personal-paper"})
        self.request(student, "POST", root + "/answer-sheet", status=201,
                     headers={"X-Exam-Session": lease["session_id"]})
        self.assertEqual(self.request(student, "GET", url)["content"], "旧题解")
        self.request(student, "GET", url + "&version=v2.0", status=409)

    def test_exam_lock_and_optional_release_also_apply_to_practice_url(self):
        path = "/problems/E1002/solution"
        self.assertIn("幂等", self.request(self.student_client, "GET", path)["content"])
        start = datetime.now(timezone.utc)
        exam = self.request(self.teacher, "POST", "/exams", status=201, data={
            "title": "课测", "classId": self.room["id"], "problemIds": ["E1002@v2.0"], "weights": [100],
            "start": start.isoformat(), "end": (start + timedelta(hours=1)).isoformat(), "status": "已发布"})
        eid = exam["id"]
        root = "/exams/" + eid
        published = root + "/grades/publish"
        linked = path + "?exam=" + eid
        self.request(self.student_client, "GET", "/problems/E1001/solution", status=403)
        lease = self.request(self.student_client, "POST", root + "/sessions", data={"client_id": "paper"})
        self.request(self.student_client, "POST", root + "/answer-sheet", status=201,
                     headers={"X-Exam-Session": lease["session_id"]})
        self.request(self.student_client, "GET", linked, status=403)
        self.request(self.student_client, "GET", path, status=403)
        with self.app.app_context():
            db().execute("UPDATE exams SET end=? WHERE id=?", (now(), eid))
            db().commit()
        self.request(self.student_client, "GET", path, status=403)
        self.request(self.teacher, "POST", published, data={"showSolutions": "false"}, status=400)
        self.request(self.teacher, "POST", published, data={})
        self.request(self.student_client, "GET", linked, status=403)
        self.request(self.student_client, "GET", path, status=403)
        self.request(self.student_client, "POST", published, data={"showSolutions": True}, status=403)
        self.request(self.teacher, "POST", published, data={"showSolutions": True})
        self.assertIn("幂等", self.request(self.student_client, "GET", linked)["content"])
        self.assertIn("幂等", self.request(self.student_client, "GET", path)["content"])
        stranger, _ = self.student("solution_stranger")
        self.request(stranger, "GET", linked, status=404)
        self.request(self.student_client, "GET", "/problems/E1001/solution?exam=" + eid, status=409)
