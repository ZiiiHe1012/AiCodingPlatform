"""Regression tests for classroom behavior that must continue to pass."""
import time
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from test.support import ApiTestCase


class CatalogContracts(ApiTestCase):
    def test_paginated_catalog_has_the_same_visible_items_as_a_single_page(self):
        student, _ = self.student("catalog_p2p")
        whole = self.request(student, "GET", "/problems?view=catalog&page_size=100")
        pages = []
        for page in range(1, (whole["total"] + 6) // 7 + 1):
            result = self.request(student, "GET", f"/problems?view=catalog&page_size=7&page={page}")
            self.assertEqual(result["total"], whole["total"])
            pages.extend(result["items"])
        self.assertEqual([row["id"] for row in pages], [row["id"] for row in whole["items"]])
        self.assertEqual(len({row["id"] for row in pages}), whole["total"])
        self.assertTrue({"E1001", "E1002", "E1013", "E1036"}.issubset({row["id"] for row in pages}))
        self.assertTrue(all("files" not in row and "private_tests" not in row for row in pages))


class ExamContracts(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.student_client, self.student_id = self.student("contract_student")
        room = self.request(self.teacher, "POST", "/classes", status=201, data={"name": "回归验证班"})
        self.request(self.student_client, "POST", "/classes/join", data={"code": room["code"]})
        now = datetime.now(timezone.utc)
        exam = self.request(self.teacher, "POST", "/exams", status=201, data={
            "title": "保存与交卷", "classId": room["id"], "problemIds": ["E1002"], "weights": [100],
            "start": (now - timedelta(minutes=1)).isoformat(), "end": (now + timedelta(minutes=30)).isoformat(),
        })
        self.exam = "/exams/" + exam["id"]
        self.draft = f"/drafts/{self.student_id}:{exam['id']}:E1002"
        self.request(self.teacher, "POST", self.exam + "/publish", data={})

    def lease(self, client):
        return self.request(self.student_client, "POST", self.exam + "/sessions", data={"client_id": client})

    def save(self, token, version, text, status=200):
        return self.request(self.student_client, "PUT", self.draft, status=status,
                            headers={"X-Exam-Session": token}, data={
                                "version": version, "activeFile": "work.py", "files": {"work.py": text},
                            })

    def test_expired_writer_cannot_overwrite_the_new_session(self):
        old = self.lease("first")["session_id"]
        self.save(old, 0, "first")
        with patch("backend.exams.time.time", return_value=time.time() + 120):
            new = self.lease("second")["session_id"]
        self.assertTrue(new)
        self.assertNotEqual(old, new)
        self.save(old, 1, "stale", status=409)
        saved = self.save(new, 1, "new")
        self.assertEqual(saved["files"], {"work.py": "new"})
        self.assertEqual(self.request(self.student_client, "GET", self.draft)["files"], saved["files"])

    def test_rejected_stale_handin_creates_no_receipt_or_submission(self):
        token = self.lease("editor")["session_id"]
        headers = {"X-Exam-Session": token}
        self.save(token, 0, "first")
        previous = self.request(self.student_client, "GET", self.exam + "/answer-summary")["versions"]
        self.save(token, 1, "newer")
        self.request(self.student_client, "POST", self.exam + "/answer-sheet", headers=headers,
                     data={"versions": previous}, status=409)
        self.request(self.student_client, "GET", self.exam + "/answer-sheet", status=404)
        self.assertEqual(self.request(self.student_client, "GET", "/submissions?view=summary"), [])
        current = self.request(self.student_client, "GET", self.exam + "/answer-summary")["versions"]
        sheet = self.request(self.student_client, "POST", self.exam + "/answer-sheet", headers=headers,
                             data={"versions": current}, status=201)
        self.assertEqual(sheet["drafts"]["E1002"]["files"], {"work.py": "newer"})
        self.assertEqual(self.request(self.student_client, "POST", self.exam + "/answer-sheet", headers=headers,
                                      data={"versions": current})["receipt"], sheet["receipt"])
        self.assertEqual(len(self.request(self.student_client, "GET", "/submissions?view=summary")), 1)
