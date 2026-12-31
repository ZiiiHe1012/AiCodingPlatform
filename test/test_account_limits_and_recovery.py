from unittest.mock import patch

from backend import backups
from test.support import ApiTestCase


class AccessAndRecoveryTests(ApiTestCase):

    def test_api_read_window_resets_without_consuming_another_keys_budget(self):
        student, _ = self.student("quota_reader")

        def issue(name):
            key = self.request(student, "POST", "/api-keys", status=201,
                               data={"name": name, "scopes": ["submissions:read"]})
            return {"Authorization": "Bearer " + key["secret"]}

        first, second = issue("甲"), issue("乙")
        with patch("backend.auth.time") as clock:
            clock.time.return_value = 600
            for _ in range(60):
                self.request(self.client, "GET", "/submissions", headers=first)
            clock.time.return_value = 659
            self.request(self.client, "GET", "/submissions", headers=first, status=429)
            self.request(self.client, "GET", "/submissions", headers=second)
            clock.time.return_value = 660
            self.request(self.client, "GET", "/submissions", headers=first)

    def test_idempotent_replay_is_allowed_at_api_pending_limit(self):
        student, _ = self.student("quota_writer")
        key = self.request(student, "POST", "/api-keys", status=201,
                           data={"name": "练习", "scopes": ["submissions:write"]})
        headers = {"Authorization": "Bearer " + key["secret"]}
        data = {"problem_version_id": "E1002", "files": {"app.py": "pass"}}
        for index in range(5):
            headers["Idempotency-Key"] = str(index)
            last = self.request(self.client, "POST", "/submissions", headers=headers, data=data, status=202)
        again = self.request(self.client, "POST", "/submissions", headers=headers, data=data, status=202)
        self.assertEqual(again["id"], last["id"])
        headers["Idempotency-Key"] = "next"
        self.request(self.client, "POST", "/submissions", headers=headers, data=data, status=429)
