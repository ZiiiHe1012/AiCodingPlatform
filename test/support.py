import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from backend import create_app, curriculum
from backend.auth import BUILTIN_ACCOUNTS
from backend.core import db, obj

FIXTURES = Path(__file__).with_name("fixtures")


def install_legacy_projects():
    records = [(p, {}, {}) for p in json.loads((FIXTURES / "catalog_seed.json").read_text(encoding="utf-8"))]
    for p, private, reference in [*records, *curriculum.projects(FIXTURES / "curriculum")]:
        db().execute("INSERT INTO projects VALUES(?, 'builtin')", (p["id"],))
        db().execute("INSERT INTO problem_versions VALUES(?,?,?,?,?,?,?)", (
            p["id"], int(p["version"][1]), p["version"], p["status"], obj(p), obj(private), obj(reference)))
    db().commit()


class ApiTestCase(TestCase):
    legacy_fixtures = True

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.app = create_app({
            "TESTING": True,
            "DATABASE": str(self.root / "test.sqlite3"),
            "BACKUP_DIR": str(self.root / "backups"),
        })
        if self.legacy_fixtures:
            with self.app.app_context():
                install_legacy_projects()
        self.client = self.app.test_client()
        self.teacher = self.login_builtin("builtin-teacher")

    def request(self, client, method, path, *, status=200, data=None, headers=None):
        response = client.open("/api/v1" + path, method=method, json=data, headers=headers)
        self.assertEqual(response.status_code, status, f"{method} {path}: {response.get_data(as_text=True)}")
        reply = response.get_json()
        self.assertEqual(reply["request_id"], response.headers["X-Request-ID"])
        return reply["data"]

    def login_builtin(self, account):
        username, password, _, _ = BUILTIN_ACCOUNTS[account]
        client = self.app.test_client()
        self.request(client, "POST", "/auth/login", data={"username": username, "password": password})
        return client

    def student(self, username):
        client = self.app.test_client()
        profile = self.request(client, "POST", "/auth/register", status=201, data={
            "username": username, "password": "test-password", "nickname": username,
        })
        return client, profile["id"]


    def pair_runner(self, student):
        code = self.request(student, "POST", "/local-runner/pair", data={})["code"]
        device = self.app.test_client(use_cookies=False)
        credentials = self.request(device, "POST", "/local-runner/connect", data={"code": code})
        headers = {"Authorization": "Runner " + credentials["token"]}
        self.request(device, "POST", "/local-runner/poll", headers=headers, data={})
        return device, headers

    def take_task(self, device, headers):
        end = time.monotonic() + 5
        while time.monotonic() < end:
            task = self.request(device, "POST", "/local-runner/poll", headers=headers, data={})["task"]
            if task:
                return task
            time.sleep(.05)
        self.fail("设备没有收到任务")
