import json
from datetime import datetime
from unittest.mock import patch

from backend import create_app
from test.support import ApiTestCase


class ApiUsageTests(ApiTestCase):
    def key(self):
        return self.request(self.teacher, "POST", "/api-keys", status=201,
                            data={"name": "private-name", "scopes": ["problems:read"]})

    @patch("backend.api_usage._now")
    def test_usage_across_days_keys_and_restart(self, clock):
        first, second = self.key(), self.key()
        clock.return_value = datetime.fromisoformat("2026-01-01T23:59:59+08:00")
        headers = {"Authorization": "Bearer " + first["secret"]}
        self.request(self.client, "GET", "/problems?x=private-query", headers=headers)
        self.request(self.teacher, "GET", "/problems")
        self.request(self.client, "GET", "/problems", headers={"Authorization": "Bearer invalid"}, status=401)
        self.request(self.client, "GET", "/users/me", headers=headers, status=403)
        clock.return_value = datetime.fromisoformat("2026-01-03T00:00:01+08:00")
        self.request(self.client, "GET", "/problems", headers=headers)
        self.request(self.client, "GET", "/problems/missing", status=404,
                     headers={"Authorization": "Bearer " + second["secret"]})
        logs = sorted(self.root.glob("*.api-logs/*.jsonl"))
        self.assertEqual(len(logs), 2)
        raw = "".join(path.read_text(encoding="utf8") for path in logs)
        for sensitive in (first["secret"], second["secret"], "private-name", "private-query"):
            self.assertNotIn(sensitive, raw)
        self.assertEqual([json.loads(line)["status"] for line in raw.splitlines()], [200, 200, 404])
        restarted = create_app({"TESTING": True, "DATABASE": self.app.config["DATABASE"]})
        result = restarted.test_cli_runner().invoke(args=["api-usage", "--days", "3"])
        self.assertEqual(result.exit_code, 0, result.exception)
        data = json.loads(result.output)
        overall = data["overall"]
        self.assertEqual((overall["total"], overall["today"]), (3, 2))
        self.assertEqual(list(overall["daily"].values()), [1, 0, 2])
        self.assertEqual(overall["trend"], "+ @")
        self.assertEqual(overall["last_call"], "2026-01-03T00:00:01.000+08:00")
        self.assertEqual(data["by_key"][first["id"]]["total"], 2)
        self.assertEqual(data["by_key"][second["id"]]["total"], 1)

    def test_log_failure_does_not_break_request(self):
        headers = {"Authorization": "Bearer " + self.key()["secret"]}
        with patch("backend.api_usage._directory", side_effect=OSError), self.assertLogs(self.app.logger, "ERROR"):
            self.request(self.client, "GET", "/problems", headers=headers)
