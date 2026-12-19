import json
import os
from unittest.mock import patch

from backend import model_client
from backend.ai_settings import ASTRA_MODEL, ASTRA_URL, model_options
from backend.core import db
from test.support import ApiTestCase


class AssistantModelTests(ApiTestCase):
    endpoint = "/settings/ai/astra"
    key = "sk-" + "offline-fixture" * 2

    def setUp(self):
        super().setUp()
        self.admin = self.login_builtin("builtin-admin")
        self.student_client, self.student_id = self.student("astra_student")
        self.request(self.admin, "PUT", "/settings/ai", data={
            "name": "base", "url": "https://base.invalid/chat", "key": "base-only",
        })

    def test_only_admin_can_write_or_remove_a_key_and_never_read_it_back(self):
        self.assertFalse(self.request(self.admin, "GET", self.endpoint)["enabled"])
        for client in [self.teacher, self.student_client]:
            for method in ["GET", "PUT", "DELETE"]:
                self.request(client, method, self.endpoint, data={"key": self.key}, status=403)
        for fields in [{"key": ""}, {"key": "sk-"}, {"key": self.key, "url": "https://other.invalid"}]:
            self.request(self.admin, "PUT", self.endpoint, data=fields, status=422)
        expected = {"model": ASTRA_MODEL, "enabled": True}
        self.assertEqual(self.request(self.admin, "PUT", self.endpoint, data={"key": self.key}), expected)
        self.assertEqual(self.request(self.admin, "GET", self.endpoint), expected)
        self.assertEqual(self.request(self.student_client, "GET", "/settings/ai/status")["model"], ASTRA_MODEL)
        self.assertFalse(self.request(self.admin, "DELETE", self.endpoint)["enabled"])
        self.assertEqual(self.request(self.student_client, "GET", "/settings/ai/status")["model"], "base")

    def test_existing_exam_and_grading_retain_the_original_model(self):
        room = self.request(self.teacher, "POST", "/classes", status=201, data={"name": "Model test"})
        self.request(self.student_client, "POST", "/classes/join", data={"code": room["code"]})
        spec = {"title": "Model", "classId": room["id"], "durationMinutes": 30,
                "problemIds": ["E1002"], "weights": [100]}

        def publish():
            exam = self.request(self.teacher, "POST", "/exams", status=201, data=spec)
            self.request(self.teacher, "POST", "/exams/" + exam["id"] + "/publish", data={})
            return exam["id"]

        old = publish()
        self.request(self.admin, "PUT", self.endpoint, data={"key": self.key})
        new = publish()
        for scope, model in [(old, "base"), (new, ASTRA_MODEL), ("practice-E1002", ASTRA_MODEL)]:
            usage = self.request(self.student_client, "GET", "/ai/usage?scope=" + scope)
            self.assertEqual((usage["model"], usage["available"]), (model, True))
        path = "/exams/" + new
        lease = self.request(self.student_client, "POST", path + "/sessions", data={"client_id": "model"})
        headers = {"X-Exam-Session": lease["session_id"]}
        self.request(self.student_client, "PUT", f"/drafts/{self.student_id}:{new}:E1002", headers=headers,
                     data={"version": 0, "files": {"app.py": "pass"}, "activeFile": "app.py"})
        receipt = self.request(self.student_client, "POST", path + "/answer-sheet", headers=headers, status=201)
        with self.app.app_context():
            snapshot = db().execute("SELECT payload FROM submissions WHERE id=?",
                                    (receipt["submissions"]["E1002"],)).fetchone()[0]
            self.assertEqual(json.loads(snapshot)["model"], "base")
            self.assertEqual(model_options()["key"], "base-only")
        self.request(self.admin, "DELETE", self.endpoint)
        self.assertTrue(self.request(self.student_client, "GET", "/ai/usage?scope=" + old)["available"])
        self.assertFalse(self.request(self.student_client, "GET", "/ai/usage?scope=" + new)["available"])

    def test_openai_requests_use_the_tunnel_and_never_forward_its_credentials(self):
        self.request(self.admin, "PUT", self.endpoint, data={"key": self.key})
        data = {"problem_version_id": "E1002", "active_file": "app.py",
                "files": {"app.py": "pass"}, "message": "Explain"}
        with (patch.dict(os.environ, {"CODELAB_OPENAI_PROXY": "http://user:pass@127.0.0.1:7890"}),
              patch.object(model_client.http.client, "HTTPSConnection") as connection):
            client = connection.return_value
            response = client.getresponse.return_value
            response.status = 200
            response.read.return_value = json.dumps({"usage": {"total_tokens": 20}, "choices": [
                {"message": {"content": json.dumps({"action": "finish", "text": "Done"})}}
            ]}).encode()
            self.request(self.student_client, "POST", "/ai/messages", data=data)
            self.assertEqual(connection.call_args.args, ("127.0.0.1", 7890))
            self.assertEqual(client.set_tunnel.call_args.args, ("api.openai.com", 443))
            self.assertEqual(set(client.set_tunnel.call_args.kwargs["headers"]), {"Proxy-Authorization"})
            request = client.request.call_args
            self.assertEqual(request.args, ("POST", "/v1/chat/completions"))
            self.assertEqual(request.kwargs["headers"]["Authorization"], "Bearer " + self.key)
            self.assertNotIn("Proxy-Authorization", request.kwargs["headers"])
            payload = json.loads(request.kwargs["body"])
            self.assertEqual((payload["model"], payload["reasoning_effort"]), (ASTRA_MODEL, "low"))
            self.assertEqual(payload["response_format"], {"type": "json_object"})
            self.assertNotIn("temperature", payload)
            self.assertEqual(ASTRA_URL, "https://api.openai.com/v1/chat/completions")
            with self.app.app_context():
                connection.reset_mock()
                model_client.chat([{"role": "user", "content": "Test"}], 200, model="base")
                self.assertEqual(connection.call_args.args[0], "base.invalid")
                client.set_tunnel.assert_not_called()
                self.assertEqual(client.request.call_args.kwargs["headers"]["Authorization"], "Bearer base-only")
