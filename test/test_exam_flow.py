from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from backend import exam_sandboxes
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

    def test_deadline_collects_the_last_saved_answer(self):
        self.save(self.alice, self.alice_draft, self.alice_headers, 0, "before deadline")
        with patch("backend.exams.now", return_value=self.deadline):
            self.save(self.alice, self.alice_draft, self.alice_headers, 1, "late change", status=409)
            sheet = self.request(self.alice, "GET", self.exam + "/answer-sheet")
        self.assertTrue(sheet["auto"])
        self.assertEqual(sheet["drafts"]["E1001"]["files"], {"work.txt": "before deadline"})

    def test_checkin_prepares_a_personal_runner_and_submission_releases_it_once(self):
        student_id = self.request(self.alice, "GET", "/users/me")["id"]
        workspace = f"/workspaces/{self.exam_id}/E1001"
        self.assertEqual(self.request(self.alice, "GET", workspace)["runner_status"], "preparing")
        with self.app.app_context(), patch.object(exam_sandboxes, "ensure_workspace") as start:
            self.assertTrue(exam_sandboxes.maintain_one())
            start.assert_called_once_with(student_id, self.exam_id)
        self.assertEqual(self.request(self.alice, "GET", workspace)["runner_status"], "ready")

        self.request(self.alice, "POST", self.exam + "/answer-sheet", headers=self.alice_headers, status=201)
        with self.app.app_context(), patch.object(exam_sandboxes, "release_workspace", return_value=True) as stop:
            self.assertTrue(exam_sandboxes.maintain_one())
            self.assertFalse(exam_sandboxes.maintain_one())
            stop.assert_called_once_with(student_id, self.exam_id)
        self.assertEqual(self.request(self.alice, "GET", workspace)["runner_status"], "closed")
