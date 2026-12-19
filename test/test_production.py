import secrets
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import click
from werkzeug.security import generate_password_hash

from backend import create_app
from backend.core import db
from backend.production import create_http_server


class ProductionEntryTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.app = create_app({"DATABASE": str(Path(self.temp.name) / "test.db"), "TESTING": True})

    def test_classroom_admin_exception_is_bound_to_one_account_revision(self):
        with self.app.app_context():
            db().execute("UPDATE users SET revision=5 WHERE username='admin'")
            db().commit()
        with patch.dict("os.environ", {"CODELAB_DEMO_ADMIN_REVISION": "5"}):
            with self.assertRaises(click.ClickException) as blocked:
                create_http_server(self.app)
            self.assertIn("teacher", str(blocked.exception))
            self.assertNotIn("admin", str(blocked.exception))
            with self.app.app_context():
                db().execute("UPDATE users SET revision=6 WHERE username='admin'")
                db().commit()
            with self.assertRaisesRegex(click.ClickException, "admin、teacher"):
                create_http_server(self.app)

    def test_bootstrap_is_atomic_and_gate_precedes_socket(self):
        # An older database may use the other builtin account's public password.
        with self.app.app_context():
            db().execute("UPDATE users SET password_hash=? WHERE username='admin'",
                         (generate_password_hash("teacher123"),))
            db().commit()
        before = self.app.test_client()
        self.assertEqual(before.post("/api/v1/auth/login", json={"username":"admin","password":"teacher123"}).status_code, 200)
        with self.assertRaisesRegex(click.ClickException, "admin、teacher"):
            create_http_server(self.app)
        new_admin, new_teacher = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
        runner = self.app.test_cli_runner()
        bad = runner.invoke(args=["init-classroom"], input=f"{new_admin}\n{new_admin}\nshort\nshort\n")
        self.assertNotEqual(bad.exit_code, 0)
        with self.assertRaisesRegex(click.ClickException, "admin、teacher"):
            create_http_server(self.app)
        good = runner.invoke(args=["init-classroom"], input=f"{new_admin}\n{new_admin}\n{new_teacher}\n{new_teacher}\n")
        self.assertEqual(good.exit_code, 0, good.output)
        self.assertNotIn(new_admin, good.output)
        self.assertEqual(runner.invoke(args=["init-classroom"]).exit_code, 0)
        self.assertEqual(before.get("/api/v1/users/me").status_code, 401)
        factory = Mock()
        with patch.dict("sys.modules", {"waitress": SimpleNamespace(create_server=factory)}):
            create_http_server(self.app, port=7234, threads=8)
        self.assertEqual(factory.call_args.kwargs["host"], "127.0.0.1")
        self.assertEqual(factory.call_args.kwargs["port"], 7234)
        self.assertEqual(factory.call_args.kwargs["trusted_proxy_headers"], {"x-forwarded-proto"})
        login = {"username": "admin", "password": new_admin}
        client = self.app.test_client()
        for origin in ("http://school.example", "https://other.example", "https://["):
            response = client.post("/api/v1/auth/login", json=login, base_url="https://school.example",
                                   headers={"Origin": origin})
            self.assertEqual(response.status_code, 403)
        ok = client.post("/api/v1/auth/login", json=login, base_url="https://school.example",
                         headers={"Origin": "https://school.example"})
        self.assertEqual(ok.status_code, 200)
        for flag in ("Secure", "HttpOnly", "SameSite=Lax"):
            self.assertIn(flag, ok.headers["Set-Cookie"])
