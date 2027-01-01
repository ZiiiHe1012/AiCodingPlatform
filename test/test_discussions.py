from datetime import datetime, timedelta, timezone

from backend.core import db, now
from test.support import ApiTestCase
from test.test_catalog_versions import project_data


class DiscussionTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.room = self.request(self.teacher, "POST", "/classes", data={"name": "软件工程"}, status=201)
        self.path = "/classes/" + self.room["id"]
        self.board = self.path + "/discussions"
        self.alice, self.aid = self.student("discussion_alice")
        self.bob, self.bid = self.student("discussion_bob")
        for student in (self.alice, self.bob):
            self.request(student, "POST", "/classes/join", data={"code": self.room["code"]})

    def post(self, **values):
        data = {"title": " 回调重复怎么办？ ", "content": "如何复现？", "category": "题目答疑",
                "problemId": "E1002", **values}
        topic = self.request(self.alice, "POST", self.board, data=data, status=201)
        return self.board + "/" + topic["id"]

    def exam(self, **changes):
        start = datetime.now(timezone.utc)
        return self.request(self.teacher, "POST", "/exams", status=201, data={
            "title": "期末考试", "classId": self.room["id"], "problemIds": ["E1002"], "weights": [100],
            "selectedParticipants": [self.aid], "start": start.isoformat(),
            "end": (start + timedelta(hours=1)).isoformat(), "status": "已发布", **changes})["id"]

    def test_filters_are_applied_before_paging(self):
        self.post(title="PyTest 旧帖")
        self.post(title="pytest 新帖")
        self.post(title="不匹配")
        self.post(title="pytest 其他分类", category="经验分享")
        path = self.board + "?q=PYtest&problem=E1002&category=题目答疑&page_size=1"
        page = self.request(self.bob, "GET", path + "&page=2")
        self.assertEqual((page["total"], [r["title"] for r in page["items"]]), (2, ["PyTest 旧帖"]))
        self.assertEqual(len(self.request(self.bob, "GET", self.board)["items"]), 4)

    def test_answers_and_teacher_actions_are_scoped_to_one_topic(self):
        path = self.post()
        other = self.post(title="如何编写单元测试？")
        answer = self.request(self.bob, "POST", path + "/replies", data={"content": "试试 **重放**"}, status=201)
        target = path + "/replies/" + answer["id"]
        self.request(self.teacher, "POST", path + "/replies",
                     data={"content": "补充一个例子", "parentId": answer["id"]}, status=201)
        self.request(self.bob, "PATCH", target, data={"accepted": True}, status=403)
        self.request(self.alice, "PATCH", target, data={"accepted": True})
        self.request(self.alice, "PATCH", target, data={"endorsed": True}, status=403)
        self.request(self.teacher, "PATCH", target, data={"endorsed": True})
        self.request(self.alice, "PATCH", path, data={"pinned": True}, status=403)
        self.request(self.teacher, "PATCH", path, data={"pinned": True})
        self.request(self.teacher, "PATCH", path, data={"closed": "false"}, status=400)
        self.request(self.teacher, "DELETE", other + "/replies/" + answer["id"], status=404)
        self.request(self.bob, "POST", other + "/replies",
                     data={"parentId": answer["id"], "content": "跨帖"}, status=404)
        thread = self.request(self.alice, "GET", path)
        self.assertTrue(thread["mine"])
        self.assertEqual(thread["acceptedId"], answer["id"])
        first, followup = thread["replies"]
        self.assertEqual(followup["parentId"], first["id"])
        self.assertTrue(first["endorsed"] and followup["teacher"])
        self.assertNotIn("user_id", first)
        items = self.request(self.bob, "GET", self.board)["items"]
        self.assertEqual((items[0]["title"], items[0]["replyCount"]), ("回调重复怎么办？", 2))
        self.assertTrue(items[0]["pinned"])
        self.assertEqual(self.request(self.alice, "GET", "/problems/E1002/discussions")[0]["count"], 2)
        self.request(self.teacher, "PATCH", path, data={"closed": True})
        self.request(self.bob, "POST", path + "/replies", data={"content": "新回复"}, status=409)
        self.request(self.alice, "PATCH", target, data={"accepted": False}, status=409)
        self.request(self.teacher, "PATCH", path, data={"closed": False})
        self.request(self.bob, "DELETE", target, status=403)
        self.request(self.teacher, "DELETE", target)
        thread = self.request(self.alice, "GET", path)
        self.assertIsNone(thread["acceptedId"])
        self.assertIsNone(thread["replies"][0]["parentId"])
        self.request(self.alice, "DELETE", path, status=403)
        self.request(self.teacher, "DELETE", path)
        self.request(self.alice, "GET", path, status=404)

    def test_removed_outsider_and_archived_class(self):
        path = self.post()
        stranger, _ = self.student("discussion_outsider")
        admin = self.login_builtin("builtin-admin")
        other = self.request(admin, "POST", "/classes", data={"name": "二班"}, status=201)
        other_board = "/classes/" + other["id"] + "/discussions"
        self.request(self.teacher, "GET", other_board, status=404)
        self.request(admin, "GET", path.replace(self.board, other_board), status=404)
        self.request(self.teacher, "DELETE", self.path + "/members/" + self.aid)
        for client in (self.alice, stranger):
            for link in (self.board, path):
                self.request(client, "GET", link, status=404)
            self.request(client, "POST", path + "/replies", data={"content": "越权"}, status=404)
            self.assertEqual(self.request(client, "GET", "/problems/E1002/discussions"), [])
        self.request(self.teacher, "PATCH", self.path, data={"archived": True})
        self.assertTrue(self.request(self.bob, "GET", path)["archived"])
        self.request(self.bob, "POST", path + "/replies", data={"content": "已归档"}, status=409)
        self.request(admin, "DELETE", path, status=409)

    def test_validates_fields_and_does_not_offer_unshared_projects(self):
        base = {"title": "提问", "category": "题目答疑", "content": "正文"}
        for changes in ({"title": " "}, {"content": " "}, {"category": "其他"}, {"title": "x"*81},
                        {"problemId": []}, {"content": "x"*10001}):
            self.request(self.alice, "POST", self.board, data={**base, **changes}, status=400)
        project = self.request(self.alice, "POST", "/problems", data={**project_data(), "title": "个人私有题"}, status=201)
        self.publish(self.alice, project)
        self.request(self.alice, "POST", self.board, data={**base, "problemId": project["id"]}, status=404)
        self.assertEqual(self.request(self.alice, "GET", "/problems/" + project["id"] + "/discussions"), [])
        data = self.request(self.teacher, "GET", self.board)
        self.assertNotIn("个人私有题", str(data))
        self.assertIn("E1002", [p["id"] for p in data["problems"]])
        self.assertNotIn("files", data["problems"][0])

    def publish(self, owner, project):
        path = "/problem-versions/" + project["problem_version_id"]
        for action in ("precheck", "publish"):
            self.request(owner, "POST", path + "/" + action, data={})

    def test_published_class_question_is_not_shared_with_another_class(self):
        second = self.request(self.teacher, "POST", "/classes", data={"name": "其他班级"}, status=201)
        self.request(self.alice, "POST", "/classes/join", data={"code": second["code"]})
        bank = self.request(self.teacher, "POST", "/banks", status=201,
                            data={"name": "课堂题", "visibility": "class", "class_id": self.room["id"]})
        project = self.request(self.teacher, "POST", "/problems", status=201, data={**project_data(), "bank_id": bank["id"]})
        link = "/problems/" + project["id"] + "/discussions"
        self.assertEqual(self.request(self.alice, "GET", link), [])
        self.publish(self.teacher, project)
        self.post(problemId=project["id"])
        self.assertEqual(self.request(self.alice, "GET", link), [{"id": self.room["id"], "name": self.room["name"], "count": 1}])
        admin = self.login_builtin("builtin-admin")
        self.request(admin, "GET", "/problems/" + project["id"], status=404)
        self.assertNotIn(project["id"], [p["id"] for p in self.request(admin, "GET", self.board)["problems"]])
        self.assertEqual(self.request(admin, "GET", link), [])
        other = "/classes/" + second["id"] + "/discussions"
        self.request(self.alice, "POST", other, status=404, data={
            "title": "跨班提问", "content": "正文", "category": "题目答疑", "problemId": project["id"]})

    def test_exam_lock_includes_early_finishers_and_other_rooms_but_not_personal_mocks(self):
        path = self.post()
        other = self.request(self.teacher, "POST", "/classes", data={"name": "另一个班"}, status=201)
        self.request(self.alice, "POST", "/classes/join", data={"code": other["code"]})
        other_board = "/classes/" + other["id"] + "/discussions"
        eid = self.exam()
        notice = {"category": "考试通知", "title": "考试安排", "content": "按时交卷", "examId": eid}
        note = self.request(self.teacher, "POST", self.board, data=notice, status=201)
        self.request(self.bob, "POST", self.board, data=notice, status=403)
        self.request(self.teacher, "POST", other_board, data=notice, status=404)
        self.request(self.teacher, "POST", self.board, data={**notice, "category": "考试复盘"}, status=409)
        self.assertEqual(len(self.request(self.bob, "GET", self.board)["items"]), 1)
        self.assertFalse(self.request(self.bob, "GET", self.board)["restricted"])
        lease = self.request(self.alice, "POST", "/exams/" + eid + "/sessions", data={"client_id": "paper"})
        self.request(self.alice, "POST", "/exams/" + eid + "/answer-sheet", status=201,
                     headers={"X-Exam-Session": lease["session_id"]})
        data = self.request(self.alice, "GET", self.board)
        self.assertTrue(data["restricted"])
        self.assertEqual([item["id"] for item in data["items"]], [note["id"]])
        self.assertEqual(self.request(self.alice, "GET", "/problems/E1002/discussions"), [])
        self.assertTrue(self.request(self.alice, "GET", other_board)["restricted"])
        self.request(self.alice, "GET", path, status=404)
        self.request(self.alice, "POST", path + "/replies", data={"content": "考中"}, status=403)
        self.request(self.alice, "POST", other_board, data=notice, status=403)
        with self.app.app_context():
            db().execute("UPDATE exams SET config=json_set(config,'$.personal',1) WHERE id=?", (eid,))
            db().commit()
        self.assertFalse(self.request(self.alice, "GET", self.board)["restricted"])

    def test_recap_only_after_grade_release_for_the_correct_class_roster_and_problem(self):
        eid = self.exam()
        data = {"title": "试题复盘", "category": "考试复盘", "examId": eid,
                "problemId": "E1002", "content": "验证自己思路"}
        with self.app.app_context():
            db().execute("UPDATE exams SET end=? WHERE id=?", (now(), eid))
            db().commit()
        self.request(self.alice, "POST", self.board, data=data, status=409)
        with self.app.app_context():
            db().execute("UPDATE exams SET published_at=? WHERE id=?", (now(), eid))
            db().commit()
        self.request(self.alice, "POST", self.board, data={**data, "problemId": "E1001"}, status=404)
        path = self.post(**data)
        self.request(self.bob, "GET", path, status=404)
        self.request(self.bob, "POST", self.board, data=data, status=404)
        self.assertEqual(self.request(self.bob, "GET", self.board)["items"], [])
        link = "/problems/E1002/discussions?exam=" + eid
        self.assertEqual(self.request(self.bob, "GET", link), [])
        self.assertEqual(self.request(self.alice, "GET", link)[0]["count"], 1)
        self.assertEqual(self.request(self.teacher, "GET", path)["examId"], eid)
