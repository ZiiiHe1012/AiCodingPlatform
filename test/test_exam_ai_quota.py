from unittest.mock import patch

from backend import evaluation, model_client
from backend.core import db
from test.support import ApiTestCase


class ExamAIQuotaTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.learner, self.user = self.student("quota_student")
        room = self.request(self.teacher, "POST", "/classes", data={"name": "Quota"}, status=201)
        self.request(self.learner, "POST", "/classes/join", data={"code": room["code"]})
        self.spec = {"title": "Quota", "durationMinutes": 60, "classId": room["id"],
                     "problemIds": ["E1002"], "weights": [100], "model": "offline"}

    def test_teacher_can_edit_each_limit_independently(self):
        draft = self.request(self.teacher, "POST", "/exams", status=201, data=self.spec)
        self.assertEqual((draft["requests"], draft["tokens"]), (0, 0))
        url = "/exams/" + draft["id"]
        for calls, tokens in [(501, 0), (0, 2000001), (0, 0)]:
            paper = self.request(self.teacher, "PATCH", url, data={"requests": calls, "tokens": tokens})
            self.assertEqual((paper["requests"], paper["tokens"]), (calls, tokens))
        for field, value in [("tokens", -1), ("requests", False), ("tokens", None), ("requests", 1.5),
                             ("requests", 2**53), ("submissionLimit", 0), ("publicRunLimit", 0)]:
            self.request(self.teacher, "PATCH", url, data={field: value}, status=422)
        self.request(self.learner, "PATCH", url, data={"requests": 0}, status=403)
        practice = self.request(self.learner, "GET", "/ai/usage?scope=practice-E1002")
        self.assertEqual((practice["request_limit"], practice["token_limit"]), (40, 60000))

    def test_calls_and_tokens_are_counted_past_the_old_caps(self):
        for calls, tokens, allowed in [(0, 0, True), (501, 0, False), (0, 2000001, False),
                                        (502, 0, True), (0, 2100000, True)]:
            with self.subTest(calls=calls, tokens=tokens):
                exam = self.request(self.teacher, "POST", "/exams", status=201,
                                    data={**self.spec, "requests": calls, "tokens": tokens})
                eid = exam["id"]
                url = "/exams/" + eid
                self.request(self.teacher, "POST", url + "/publish", data={})
                lease = self.request(self.learner, "POST", url + "/sessions", data={"client_id": "quota"})
                with self.app.app_context():
                    db().execute("INSERT INTO evaluation_usage VALUES(?,?,501,2000001)", (self.user, eid))
                    db().commit()
                job = self.request(self.learner, "POST", "/ai/messages", status=202,
                                   headers={"X-Exam-Session": lease["session_id"]},
                                   data={"exam_id": eid, "problem_version_id": "E1002", "async": True,
                                         "message": "Check this function", "active_file": "app.py",
                                         "files": {"app.py": "test = 123"}})
                with (self.app.app_context(),
                      patch.object(model_client, "model_options", return_value={"url": "https://model.invalid", "name": "offline"}),
                      patch.object(model_client, "chat", return_value=({"action": "finish", "text": "OK"}, 37)) as chat):
                    self.assertTrue(evaluation.work_once(job["id"]))
                self.assertEqual(chat.call_count, int(allowed))
                result = self.request(self.learner, "GET", "/jobs/" + job["id"])
                self.assertEqual(result["status"], "done" if allowed else "failed", result.get("error"))
                usage = self.request(self.learner, "GET", "/ai/usage?scope=" + eid)
                self.assertEqual((usage["request_limit"], usage["token_limit"]), (calls, tokens))
                self.assertEqual((usage["requests"], usage["tokens"]), (501 + allowed, 2000001 + 37 * allowed))
                self.assertEqual((usage["reserved_requests"], usage["reserved_tokens"]), (0, 0))
