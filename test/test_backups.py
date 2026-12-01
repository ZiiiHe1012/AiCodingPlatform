from backend import create_app
from backend.auth import COOKIE
from test.support import ApiTestCase


class BackupTests(ApiTestCase):
    def test_restore_recovers_profile_and_revokes_only_copied_session(self):
        username = "backup_student"
        student, user_id = self.student(username)
        old_cookie = student.get_cookie(COOKIE).value
        cli = self.app.test_cli_runner()
        backup = cli.invoke(args=["backup"])
        self.assertEqual(backup.exit_code, 0, backup.output)

        self.request(student, "PATCH", "/users/me", data={"nickname": "备份后修改"})
        destination = self.root / "restored.sqlite3"
        restore = cli.invoke(args=["restore", backup.output.strip(), str(destination)])
        self.assertEqual(restore.exit_code, 0, restore.output)
        self.assertTrue(destination.is_file())

        recovered = create_app({
            "TESTING": True, "DATABASE": str(destination), "BACKUP_DIR": str(self.root / "backups"),
        }).test_client()
        recovered.set_cookie(COOKIE, old_cookie)
        self.request(recovered, "GET", "/users/me", status=401)
        self.request(recovered, "POST", "/auth/login", data={
            "username": username, "password": "test-password",
        })
        profile = self.request(recovered, "GET", "/users/me")
        self.assertEqual((profile["id"], profile["nickname"]), (user_id, username))
        live_profile = self.request(student, "GET", "/users/me")
        self.assertEqual(live_profile["nickname"], "备份后修改")
