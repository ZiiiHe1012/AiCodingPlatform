from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from backend import assessments, evaluation, local_runner
from test.support import ApiTestCase


class ExamFlowTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.alice, alice_id = self.student("alice")
        self.bob, bob_id = self.student("bobby")
        room = self.request(self.teacher, "POST", "/classes", data={"name": "考试班"}, status=201)
        for student in (self.alice, self.bob):
            self.request(student, "POST", "/classes/join", data={"code": room["code"]})

        now = datetime.now(timezone.utc)
        self.deadline = (now + timedelta(hours=1)).isoformat(timespec="milliseconds")
        exam = self.request(self.teacher, "POST", "/exams", status=201, data={
            "title": "工程考试", "start": (now - timedelta(minutes=5)).isoformat(),
            "end": self.deadline, "classId": room["id"], "problemIds": ["E1001"], "weights": [100],
        })
        self.exam_id = exam["id"]
        self.exam = f"/exams/{self.exam_id}"
        self.request(self.teacher, "POST", self.exam + "/publish", data={})
        self.alice_draft = f"/drafts/{alice_id}:{self.exam_id}:E1001"
        self.bob_draft = f"/drafts/{bob_id}:{self.exam_id}:E1001"
        self.alice_headers = self.enter(self.alice)

    def enter(self, client):
        lease = self.request(client, "POST", self.exam + "/sessions", data={"client_id": "editor"})
        self.assertFalse(lease["read_only"])
        return {"X-Exam-Session": lease["session_id"]}

    def save(self, client, path, headers, version, content, status=200):
        return self.request(client, "PUT", path, headers=headers, status=status, data={
            "files": {"work.txt": content}, "activeFile": "work.txt", "version": version,
        })

    def test_stale_hand_in_never_builds_submissions(self):
        self.save(self.alice, self.alice_draft, self.alice_headers, 0, "first")
        with patch("backend.assessments.record", return_value="unused") as record:
            self.request(self.alice, "POST", self.exam + "/answer-sheet", headers=self.alice_headers,
                         data={"versions": {"E1001": 0}}, status=409)
            record.assert_not_called()

    def test_save_during_hand_in_forces_reconfirmation(self):
        self.save(self.alice, self.alice_draft, self.alice_headers, 0, "first")
        prepare = assessments.prepare

        def concurrent_save(*args):
            self.save(self.alice, self.alice_draft, self.alice_headers, 1, "second")
            return prepare(*args)

        with patch.object(assessments, "prepare", side_effect=concurrent_save):
            self.request(self.alice, "POST", self.exam + "/answer-sheet", headers=self.alice_headers,
                         data={"versions": {"E1001": 1}}, status=409)
        self.request(self.alice, "GET", self.exam + "/answer-sheet", status=404)
        sheet = self.request(self.alice, "POST", self.exam + "/answer-sheet", headers=self.alice_headers,
                             data={"versions": {"E1001": 2}}, status=201)
        self.assertEqual(sheet["drafts"]["E1001"]["files"]["work.txt"], "second")

    def test_stale_save_preserves_latest_draft_and_restore_adds_a_version(self):
        first = self.save(self.alice, self.alice_draft, self.alice_headers, 0, "first")
        latest = self.save(self.alice, self.alice_draft, self.alice_headers, first["version"], "second")
        self.save(self.alice, self.alice_draft, self.alice_headers, first["version"], "stale", status=409)
        self.assertEqual(self.request(self.alice, "GET", self.alice_draft), latest)

        restored = self.request(self.alice, "POST", self.alice_draft + "/restore", headers=self.alice_headers,
                                data={"version": first["version"], "expected_version": latest["version"]})
        self.assertEqual(restored["files"], first["files"])
        self.assertEqual(restored["version"], 3)
        self.assertEqual(self.request(self.alice, "GET", self.alice_draft), restored)
        versions = self.request(self.alice, "GET", self.alice_draft + "/versions")
        self.assertEqual([item["version"] for item in versions], [3, 2, 1])

    def test_students_keep_separate_workspaces_drafts_and_receipts(self):
        bob_headers = self.enter(self.bob)
        workspace = f"/workspaces/{self.exam_id}/E1001"
        alice_workspace = self.request(self.alice, "GET", workspace)
        bob_workspace = self.request(self.bob, "GET", workspace)
        self.assertNotEqual(alice_workspace["id"], bob_workspace["id"])
        self.save(self.alice, self.alice_draft, self.alice_headers, 0, "Alice's answer")
        self.save(self.bob, self.bob_draft, bob_headers, 0, "Bob's answer")
        self.request(self.bob, "GET", self.alice_draft, status=403)

        sheet = self.exam + "/answer-sheet"
        alice_sheet = self.request(self.alice, "POST", sheet, headers=self.alice_headers, status=201)
        self.assertEqual(alice_sheet["drafts"]["E1001"]["files"], {"work.txt": "Alice's answer"})
        self.assertEqual(set(alice_sheet["submissions"]), {"E1001"})
        self.assertFalse(alice_sheet["auto"])
        self.assertEqual(self.request(self.alice, "POST", sheet, headers=self.alice_headers), alice_sheet)
        self.save(self.alice, self.alice_draft, self.alice_headers, 1, "too late", status=409)
        self.assertEqual(self.request(self.alice, "GET", sheet), alice_sheet)

        self.request(self.bob, "GET", sheet, status=404)
        bob_sheet = self.request(self.bob, "POST", sheet, headers=bob_headers, status=201)
        self.assertNotEqual(bob_sheet["receipt"], alice_sheet["receipt"])
        self.assertEqual(bob_sheet["drafts"]["E1001"]["files"], {"work.txt": "Bob's answer"})

    def test_reloaded_editor_keeps_its_lease_after_a_late_close(self):
        renewed = self.request(self.alice, "POST", self.exam + "/sessions", data={
            "client_id": "editor", "fresh_document": True,
        })
        self.assertNotEqual(renewed["session_id"], self.alice_headers["X-Exam-Session"])
        self.request(self.alice, "DELETE", self.exam + "/sessions", headers=self.alice_headers)
        other = self.request(self.alice, "POST", self.exam + "/sessions", data={"client_id": "second"})
        self.assertTrue(other["read_only"])
        self.save(self.alice, self.alice_draft, {"X-Exam-Session": renewed["session_id"]}, 0, "still editing")

    def test_long_chat_preserves_latest_code_through_restore_and_hand_in(self):
        chat = [{"role": "user", "text": str(i)} for i in range(500)]
        chat.append({"role": "assistant", "text": "答" * 50000 + "尾", "requestId": "REQ-123"})
        payload = {"files": {"work.txt": "latest"}, "activeFile": "work.txt", "version": 0,
                   "explanation": "notes", "aiHistory": chat}
        saved = self.request(self.alice, "PUT", self.alice_draft, headers=self.alice_headers, data=payload)
        self.assertEqual(len(saved["aiHistory"]), 500)
        self.assertEqual(saved["aiHistory"][0], chat[1])
        self.assertEqual(saved["aiHistory"][-1], {**chat[-1], "text": "答" * 50000})
        self.save(self.alice, self.alice_draft, self.alice_headers, 1, "other")
        self.request(self.alice, "POST", self.alice_draft + "/restore", headers=self.alice_headers,
                     data={"version": 1, "expected_version": 2})
        sheet = self.request(self.alice, "POST", self.exam + "/answer-sheet", headers=self.alice_headers,
                             data={"versions": {"E1001": 3}}, status=201)
        final = sheet["drafts"]["E1001"]
        self.assertEqual(final["files"], payload["files"])
        self.assertEqual(final["explanation"], "notes")
        self.assertEqual(final["aiHistory"], saved["aiHistory"])
        self.assertIn("E1001", sheet["submissions"])

    def test_invalid_chat_is_still_rejected(self):
        for chat in ({}, [{"role": "system", "text": "hi"}], [{"role": "user", "text": 42}]):
            self.request(self.alice, "PUT", self.alice_draft, headers=self.alice_headers, status=422,
                         data={"files": {"work.txt": "code"}, "activeFile": "work.txt",
                               "version": 0, "aiHistory": chat})

    def test_deadline_collects_the_last_saved_answer(self):
        self.save(self.alice, self.alice_draft, self.alice_headers, 0, "before deadline")
        with patch("backend.exams.now", return_value=self.deadline):
            self.save(self.alice, self.alice_draft, self.alice_headers, 1, "late change", status=409)
            self.request(self.alice, "POST", self.alice_draft + "/restart", headers=self.alice_headers,
                         data={"versions": {"E1001": 1}, "problem_version": "v1.0"}, status=409)
            sheet = self.request(self.alice, "GET", self.exam + "/answer-sheet")
        self.assertTrue(sheet["auto"])
        self.assertEqual(sheet["drafts"]["E1001"]["files"], {"work.txt": "before deadline"})

    def test_exam_progress_and_hand_in_check_use_saved_work_without_exposing_code(self):
        progress = self.exam + "/progress"
        summary = self.exam + "/answer-summary"
        self.request(self.alice, "GET", progress, status=403)
        self.request(self.teacher, "GET", summary, status=403)
        opened = self.request(self.teacher, "GET", progress)
        self.assertEqual((opened["total"], opened["online"], opened["submitted"]), (2, 1, 0))
        self.assertFalse(self.request(self.alice, "GET", summary)["items"][0]["answered"])
        self.save(self.alice, self.alice_draft, self.alice_headers, 0, "private answer")
        checked = self.request(self.alice, "GET", summary)
        self.assertTrue(checked["items"][0]["answered"])
        self.assertFalse(self.request(self.bob, "GET", summary)["items"][0]["answered"])
        self.assertNotIn("private answer", str(self.request(self.teacher, "GET", progress)))
        self.save(self.alice, self.alice_draft, self.alice_headers, 1, "changed after confirmation")
        self.request(self.alice, "POST", self.exam + "/answer-sheet", headers=self.alice_headers,
                     status=409, data={"versions": checked["versions"]})
        updated = self.request(self.alice, "GET", summary)
        receipt = self.request(self.alice, "POST", self.exam + "/answer-sheet", headers=self.alice_headers,
                               status=201, data={"versions": updated["versions"]})
        self.assertEqual(receipt["drafts"]["E1001"]["version"], 2)
        after = self.request(self.teacher, "GET", progress)
        self.assertEqual((after["online"], after["submitted"]), (0, 1))

    def test_client_clock_cannot_hand_in_early_on_behalf_of_the_scheduler(self):
        self.request(self.alice, "POST", self.exam + "/answer-sheet", headers=self.alice_headers,
                     status=409, data={"auto": True})
        self.request(self.alice, "GET", self.exam + "/answer-sheet", status=404)
        with patch("backend.exams.now", return_value=self.deadline):
            sheet = self.request(self.alice, "POST", self.exam + "/answer-sheet", headers=self.alice_headers,
                                 data={"auto": True})
        self.assertTrue(sheet["auto"])

    def test_checkin_uses_the_student_device_and_handin_invalidates_outstanding_work(self):
        workspace = f"/workspaces/{self.exam_id}/E1001"
        self.assertEqual(self.request(self.alice, "GET", workspace)["runner_status"], "unavailable")
        device, headers = self.pair_runner(self.alice)
        self.assertEqual(self.request(self.alice, "GET", workspace)["runner_status"], "ready")
        job = self.request(self.alice, "POST", "/runs", status=202, headers=self.alice_headers, data={
            "async": True, "exam_id": self.exam_id, "problem_version_id": "E1001", "files": {"notes.txt": "mine"},
        })
        with self.app.app_context():
            self.assertFalse(evaluation.work_once(job["id"]))
        task = self.take_task(device, headers)
        self.request(self.alice, "POST", self.exam + "/answer-sheet", headers=self.alice_headers, status=201)
        self.request(device, "POST", "/local-runner/result", headers=headers, status=409, data={
            "id": task["id"], "nonce": task["nonce"], "code": 0, "output": "late", "timed_out": False,
        })
        with self.app.app_context():
            local_runner.maintain()
        self.assertEqual(self.request(self.alice, "GET", "/jobs/" + job["id"])["status"], "cancelled")
        self.assertEqual(self.request(self.alice, "GET", workspace)["runner_status"], "closed")
