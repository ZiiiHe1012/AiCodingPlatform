from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from flask import g
from werkzeug.exceptions import Forbidden, Unauthorized

from app import create_app
from backend import auth
from backend.core import db, fail, require


class AppContractTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.dist = root / "dist"
        self.dist.mkdir()
        # Use a private release tree so the tests do not depend on a particular frontend build.
        with patch("backend.__file__", str(root / "backend" / "__init__.py")):
            self.app = create_app({"TESTING": True, "DATABASE": str(root / "db" / "test.sqlite3"),
                                   "BACKUP_DIR": str(root / "backups")})
        self.client = self.app.test_client()

    def test_public_health_and_api_errors_share_the_request_contract(self):
        health = self.client.get("/api/v1/health")
        self.assertEqual(health.json["data"], {"status": "ok"})
        invalid = self.client.post("/api/v1/auth/login", json=[])
        anonymous = self.client.get("/api/v1/missing")
        username, password, _, _ = auth.BUILTIN_ACCOUNTS["builtin-teacher"]
        login = self.client.post("/api/v1/auth/login", json={"username": username, "password": password})
        self.assertEqual(login.status_code, 200)
        missing = self.client.get("/api/v1/missing")
        cases = [(health, 200, "OK"), (invalid, 400, "BAD_REQUEST"),
                 (anonymous, 401, "UNAUTHORIZED"), (missing, 404, "NOT_FOUND")]
        for response, status, code in cases:
            with self.subTest(status=status):
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.json["code"], code)
                self.assertEqual(response.json["request_id"], response.headers["X-Request-ID"])
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
                if status >= 400:
                    self.assertIsNone(response.json["data"])
        self.assertEqual(len({response.json["request_id"] for response, _, _ in cases}), len(cases))

    def test_origin_check_precedes_writes_but_allows_preflight(self):
        path = "/api/v1/auth/login"
        username, password, _, _ = auth.BUILTIN_ACCOUNTS["builtin-teacher"]
        login = {"username": username, "password": password}
        for origin in ("https://localhost", "http://other.example", "http://["):
            with self.subTest(origin=origin):
                response = self.client.post(path, json=login, headers={"Origin": origin})
                self.assertEqual(response.status_code, 403)
                self.assertIsNone(self.client.get_cookie(auth.COOKIE))
        self.assertEqual(self.client.options("/api/v1/users/me").status_code, 200)
        response = self.client.post(path, json=login, headers={"Origin": "http://localhost"})
        self.assertEqual(response.status_code, 200)

    def test_failed_request_rolls_back_pending_database_writes(self):
        @self.app.get("/rollback")
        def rollback():
            db().execute("UPDATE users SET enabled=0 WHERE id='builtin-teacher'")
            fail(409, "冲突")

        self.assertEqual(self.client.get("/rollback").status_code, 409)
        with self.app.app_context():
            row = db().execute("SELECT enabled FROM users WHERE id='builtin-teacher'").fetchone()
            self.assertEqual(row["enabled"], 1)

    def test_role_check_distinguishes_missing_identity_and_forbidden_role(self):
        with self.app.app_context():
            g.user = None
            with self.assertRaises(Unauthorized):
                require("teacher")
            g.user = {"role": "student"}
            with self.assertRaises(Forbidden):
                require("teacher", "admin")
            require()
            require("teacher", "student")

    def test_frontend_fallback_and_latest_compatible_asset_release(self):
        (self.dist / "index.html").write_bytes(b"home")
        for path in ("/", "/workspace/123"):
            with self.client.get(path) as page:
                self.assertEqual(page.data, b"home")
                self.assertEqual(page.headers["Cache-Control"], "no-cache")
        for stamp in ("20260101T010000000Z", "20260102T010000000Z", "20260103T010000000Z"):
            release = self.dist / "assets" / stamp
            release.mkdir(parents=True)
            if stamp != "20260103T010000000Z":
                (release / "Workspace.js").write_bytes(stamp.encode())
        path = "/assets/Workspace.js"
        redirect = self.client.get(path)
        self.assertEqual(redirect.status_code, 302)
        self.assertEqual(redirect.location, "/assets/20260102T010000000Z/Workspace.js")
        with self.client.get(redirect.location) as asset:
            self.assertEqual(asset.data, b"20260102T010000000Z")
            self.assertEqual(asset.headers["Cache-Control"], "no-cache")
        self.assertEqual(self.client.get("/assets/missing.js").status_code, 404)
        (self.dist / "assets" / "Workspace.js").write_bytes(b"direct")
        with self.client.get(path) as direct:
            self.assertEqual(direct.data, b"direct")

    @patch("backend.run_simple")
    def test_serve_requires_custom_builtin_passwords_only_for_nonlocal_hosts(self, serve):
        runner = self.app.test_cli_runner()
        for host in ("127.0.0.1", "LOCALHOST."):
            result = runner.invoke(args=["serve", "--host", host])
            self.assertEqual(result.exit_code, 0, result.output)
            serve.assert_called_once_with(host, 4173, self.app, threaded=True, use_reloader=False, use_debugger=False)
            serve.reset_mock()

        args = ["serve", "--host", "0.0.0.0", "--port", "5010"]
        blocked = runner.invoke(args=args)
        self.assertEqual(blocked.exit_code, 1)
        self.assertIn("admin、teacher", blocked.output)
        serve.assert_not_called()
        with self.app.app_context():
            for user_id in auth.BUILTIN_ACCOUNTS:
                auth.replace_password(user_id, "custom-" + user_id)
            db().commit()
        result = runner.invoke(args=args)
        self.assertEqual(result.exit_code, 0, result.output)
        serve.assert_called_once_with("0.0.0.0", 5010, self.app, threaded=True, use_reloader=False, use_debugger=False)
