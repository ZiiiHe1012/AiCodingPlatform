from test.support import ApiTestCase


class ExamRegressionTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.student_client, self.uid = self.student("exam_reader")
        self.room = self.request(self.teacher, "POST", "/classes", data={"name": "测试课"}, status=201)
        self.request(self.student_client, "POST", "/classes/join", data={"code": self.room["code"]})
        self.paper = {"title": "限时练习", "durationMinutes": 35, "classId": self.room["id"],
                      "problemIds": ["E1002@v2.0"], "weights": [100]}

    def publish(self, **options):
        paper = self.request(self.teacher, "POST", "/exams", data={**self.paper, **options}, status=201)
        self.path = "/exams/" + paper["id"]
        return self.request(self.teacher, "POST", self.path + "/publish", data={})

    def test_published_roster_survives_removal_and_excludes_late_joiners(self):
        paper = self.publish()
        self.request(self.teacher, "DELETE", f"/classes/{self.room['id']}/members/{self.uid}")
        late, _ = self.student("late_joiner")
        self.request(late, "POST", "/classes/join", data={"code": self.room["code"]})
        self.request(late, "GET", self.path, status=404)
        visible = self.request(self.student_client, "GET", self.path)
        self.assertEqual(visible["snapshots"][0]["version"], "v2.0")
        self.assertEqual(self.request(self.teacher, "GET", self.path)["participantIds"], [self.uid])
        self.assertNotIn("participantIds", visible)
        self.assertEqual(visible["id"], paper["id"])

    def test_pinned_and_unpinned_references_cannot_duplicate_one_problem(self):
        for second in ("E1002", "E1002@v1.0", "E1002@v2.0"):
            with self.subTest(second=second):
                data = {**self.paper, "problemIds": ["E1002@v2.0", second], "weights": [40, 60]}
                self.request(self.teacher, "POST", "/exams", data=data, status=422)
        self.assertEqual(self.request(self.teacher, "GET", "/exams"), [])
