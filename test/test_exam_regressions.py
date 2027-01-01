from backend.core import db, now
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

    def test_overview_and_single_question_keep_the_frozen_versions_and_answers(self):
        full = self.publish(problemIds=["E1002@v2.0", "E1001"], weights=[40, 60])
        student = self.student_client
        summary = self.request(student, "GET", self.path + "?view=summary")
        self.assertEqual(summary["snapshots"], [{k:v for k,v in p.items() if k != "files"} for p in full["snapshots"]])
        selected = self.request(student, "GET", self.path + "?problem=E1002")
        self.assertEqual(selected["snapshots"], full["snapshots"][:1])
        lease = self.request(student, "POST", self.path + "/sessions", data={"client_id": "editor"})
        headers = {"X-Exam-Session": lease["session_id"]}
        for pid in full["problemIds"]:
            self.request(student, "PUT", f"/drafts/{self.uid}:{full['id']}:{pid}", headers=headers,
                         data={"version": 0, "activeFile": "a.py", "files": {"a.py": pid}})
        receipt = self.request(student, "POST", self.path + "/answer-sheet?view=summary", status=201, headers=headers)
        self.assertNotIn("drafts", receipt)
        self.assertNotIn("finalDrafts", self.request(student, "GET", self.path + "?view=summary"))
        saved = self.request(student, "GET", self.path + "/answer-sheet")
        self.assertEqual(saved["receipt"], receipt["receipt"])
        self.assertEqual(set(saved["drafts"]), set(full["problemIds"]))
        selected = self.request(student, "GET", self.path + "?problem=E1001")
        self.assertEqual(selected["finalDrafts"], {"E1001": saved["drafts"]["E1001"]})

    def test_partial_draft_and_automatic_hand_in_use_the_frozen_template(self):
        paper = self.publish(problemIds=["E1015"])
        problem, = paper["snapshots"]
        student = self.student_client
        lease = self.request(student, "POST", self.path + "/sessions", data={"client_id": "editor"})
        file = next(iter(problem["files"]))
        changed = {file: "answer = 42"}
        self.request(student, "PUT", f"/drafts/{self.uid}:{paper['id']}:E1015",
                     headers={"X-Exam-Session": lease["session_id"]},
                     data={"version": 0, "activeFile": file, "baseVersion": problem["version"], "files": changed})
        draft = self.request(student, "GET", self.path + "?problem=E1015")["currentDraft"]
        self.assertEqual(draft["files"], changed)
        self.assertEqual(draft["baseVersion"], problem["version"])
        summary = self.request(student, "GET", self.path + "/answer-summary")
        self.assertTrue(summary["items"][0]["answered"])
        with self.app.app_context():
            db().execute("UPDATE drafts SET data=json_remove(data,'$.answered')")
            db().execute("UPDATE problem_versions SET metadata=json_remove(metadata,'$.files') WHERE problem_id='E1015'")
            db().commit()
        self.assertEqual(self.request(student, "GET", self.path + "/answer-summary"), summary)
        with self.app.app_context():
            db().execute("UPDATE exams SET end=? WHERE id=?", (now(), paper["id"]))
            db().commit()
        sheet = self.request(student, "GET", self.path + "/answer-sheet")
        self.assertTrue(sheet["auto"])
        self.assertEqual(sheet["drafts"]["E1015"]["files"], problem["files"] | changed)
        self.assertEqual(self.request(student, "GET", self.path + "?problem=E1015")["finalDrafts"], sheet["drafts"])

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

    def test_failed_restore_does_not_append_history_or_change_active_file(self):
        path = f"/drafts/{self.uid}:practice-E1002:E1002"
        data = {"version": 0, "files": {"calc.py": "value = 1"}, "activeFile": "calc.py"}
        saved = self.request(self.student_client, "PUT", path, data=data)
        for version, expected, status in ((99, 1, 404), (1, 0, 409)):
            self.request(self.student_client, "POST", path + "/restore", status=status,
                         data={"version": version, "expected_version": expected})
        self.assertEqual(self.request(self.student_client, "GET", path), saved)
        self.assertEqual(len(self.request(self.student_client, "GET", path + "/versions")), 1)

    def test_browser_workspace_identity_depends_on_owner_and_scope(self):
        practice = "/workspaces/practice-E1002/E1002?runtime=browser"
        other, _ = self.student("another_user")
        own = self.request(self.student_client, "GET", practice)
        self.assertEqual(own["runner_status"], "ready")
        self.assertEqual(self.request(self.student_client, "GET", practice)["id"], own["id"])
        self.assertNotEqual(self.request(other, "GET", practice)["id"], own["id"])
        self.request(other, "GET", "/workspaces/practice-E1001/E1002", status=404)
        paper = self.publish()
        url = f"/workspaces/{paper['id']}/E1002?runtime=browser"
        self.assertNotEqual(self.request(self.student_client, "GET", url)["id"], own["id"])
        self.request(other, "GET", url, status=404)

    def test_replayed_empty_sheet_is_identical_and_closes_browser_workspace(self):
        paper = self.publish()
        session = self.request(self.student_client, "POST", self.path + "/sessions", data={"client_id": "writer"})
        headers = {"X-Exam-Session": session["session_id"]}
        path = self.path + "/answer-sheet"
        first = self.request(self.student_client, "POST", path, headers=headers, status=201)
        self.assertEqual(first["submissions"], {})
        self.assertEqual(self.request(self.student_client, "POST", path, headers=headers), first)
        url = f"/workspaces/{paper['id']}/E1002?runtime=browser"
        self.assertEqual(self.request(self.student_client, "GET", url)["runner_status"], "closed")

    def test_roster_subset_is_revalidated_when_publishing_a_draft(self):
        options = {**self.paper, "selectedParticipants": [self.uid]}
        draft = self.request(self.teacher, "POST", "/exams", status=201, data=options)
        self.request(self.teacher, "DELETE", f"/classes/{self.room['id']}/members/{self.uid}")
        path = "/exams/" + draft["id"]
        self.request(self.teacher, "POST", path + "/publish", data={}, status=422)
        self.assertEqual(self.request(self.teacher, "GET", path)["status"], "草稿")
