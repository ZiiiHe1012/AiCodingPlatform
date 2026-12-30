from unittest.mock import patch

from backend import auth
from backend.core import db, digest
from test.support import ApiTestCase


class AuthSessionTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.app.config.update(INVITE_ONLY=False, COOKIE_SECURE=False)
        self.account = {"username": "User_123", "password": "test-password", "nickname": "  学员  "}

    def test_registration_validates_each_field_and_reserves_names_case_insensitively(self):
        for field, invalid in {
            "username": [None, "abc", "a" * 33, "user-name"],
            "password": [None, "short", " " * 8, "x" * 65],
            "nickname": ["  ", "名" * 25],
        }.items():
            for value in invalid:
                with self.subTest(field=field, value=value):
                    self.request(self.client, "POST", "/auth/register", status=422,
                                 data={**self.account, field: value})
        self.request(self.client, "GET", "/users/me", status=401)
        user = self.request(self.client, "POST", "/auth/register", status=201,
                            data={**self.account, "role": "admin"})
        self.assertEqual((user["username"], user["nickname"], user["role"]), ("user_123", "学员", "student"))
        self.assertNotIn("password_hash", user)
        self.request(self.client, "POST", "/auth/register", status=409,
                     data={**self.account, "username": "USER_123"})
        self.assertEqual(self.request(self.client, "GET", "/users/me"), user)

    def test_profile_patch_is_partial_and_cannot_change_identity(self):
        user = self.request(self.client, "POST", "/auth/register", status=201, data=self.account)
        fields = {"bio": "简介", "avatar": "green", "className": "一班", "skills": ["Python", "SQL"]}
        self.request(self.client, "PATCH", "/users/me",
                     data={**fields, "role": "admin", "id": "builtin-admin", "username": "admin"})
        self.request(self.client, "PATCH", "/users/me", data={"nickname": "  新名字 ", "bio": ""})
        expected = {**user, **fields, "nickname": "新名字", "bio": ""}
        self.assertEqual(self.request(self.client, "GET", "/users/me"), expected)
        for invalid in ("Python", ["x"] * 21, [" "], ["x" * 33]):
            with self.subTest(skills=invalid):
                self.request(self.client, "PATCH", "/users/me", status=422,
                             data={"nickname": "无效变更", "skills": invalid})
        self.assertEqual(self.request(self.client, "GET", "/users/me"), expected)

    @patch("backend.auth.time")
    def test_login_limit_expires_at_ten_minutes_and_success_clears_failures(self, clock):
        clock.time.return_value = 1_800_000_000
        self.request(self.client, "POST", "/auth/register", status=201, data=self.account)
        self.request(self.client, "POST", "/auth/logout")
        wrong = {"username": " USER_123 ", "password": "wrong-password"}
        for _ in range(5):
            self.request(self.client, "POST", "/auth/login", status=401, data=wrong)
        clock.time.return_value += 599
        self.request(self.client, "POST", "/auth/login", status=429, data=self.account)
        self.request(self.client, "GET", "/users/me", status=401)
        clock.time.return_value += 1
        self.request(self.client, "POST", "/auth/login", status=401, data=wrong)
        with self.app.app_context():
            limit = db().execute("SELECT count,since FROM login_limits WHERE name='user_123'").fetchone()
            self.assertEqual(tuple(limit), (1, clock.time.return_value))
        self.request(self.client, "POST", "/auth/login", data=self.account)
        with self.app.app_context():
            self.assertIsNone(db().execute("SELECT 1 FROM login_limits WHERE name='user_123'").fetchone())

    @patch("backend.auth.time")
    def test_session_lifetime_rotation_and_expired_token_cleanup(self, clock):
        clock.time.return_value = 1_800_000_000
        self.app.config["COOKIE_SECURE"] = True
        user = self.request(self.client, "POST", "/auth/register", status=201, data={**self.account, "remember": 1})
        original = self.client.get_cookie(auth.COOKIE)
        self.assertIsNone(original.max_age)
        self.assertTrue(original.secure and original.http_only)
        self.assertEqual(original.same_site, "Lax")
        with self.app.app_context():
            session = db().execute("SELECT expires FROM sessions WHERE token=?", (digest(original.value),)).fetchone()
            self.assertEqual(session["expires"], clock.time.return_value + 86400)

        other = self.app.test_client()
        self.request(other, "POST", "/auth/login", data=self.account)
        self.request(self.client, "POST", "/auth/login", data={**self.account, "remember": True})
        remembered = self.client.get_cookie(auth.COOKIE)
        self.assertEqual(remembered.max_age, 30 * 86400)
        replay = self.app.test_client()
        replay.set_cookie(auth.COOKIE, original.value)
        self.request(replay, "GET", "/users/me", status=401)
        clock.time.return_value += 86400
        self.request(other, "GET", "/users/me", status=401)
        self.request(other, "POST", "/auth/login", data=self.account)
        with self.app.app_context():
            rows = db().execute("SELECT token FROM sessions WHERE user_id=?", (user["id"],))
            tokens = {row["token"] for row in rows}
            self.assertEqual(tokens, {digest(remembered.value), digest(other.get_cookie(auth.COOKIE).value)})
        clock.time.return_value += 29 * 86400 - 1
        self.request(self.client, "GET", "/users/me")
        clock.time.return_value += 1
        self.request(self.client, "GET", "/users/me", status=401)

    def test_password_change_revokes_other_sessions_and_records_actor(self):
        username, password, nickname, _ = auth.BUILTIN_ACCOUNTS["builtin-teacher"]
        second = self.login_builtin("builtin-teacher")
        change = {"old_password": password, "new_password": "new-teacher-password"}
        path = "/users/me/password"
        self.request(self.teacher, "POST", path, status=403, data={**change, "old_password": "wrong"})
        self.request(self.teacher, "POST", path, status=422,
                     data={**change, "new_password": auth.BUILTIN_ACCOUNTS["builtin-admin"][1]})
        self.request(second, "GET", "/users/me")
        self.request(self.teacher, "POST", path, data=change)
        self.assertIsNone(self.teacher.get_cookie(auth.COOKIE))
        self.request(second, "GET", "/users/me", status=401)
        self.request(second, "POST", "/auth/login", status=401, data={"username": username, "password": password})
        self.request(second, "POST", "/auth/login", data={"username": username, "password": change["new_password"]})
        with self.app.app_context():
            rows = db().execute("SELECT actor,user_id FROM audits WHERE action='修改密码'")
            self.assertEqual([tuple(row) for row in rows], [(nickname, "builtin-teacher")])

    def test_conflicting_builtin_name_is_migrated_once_without_granting_privileges(self):
        legacy, user_id = self.student("legacy")
        self.student("admin_previous")
        with self.app.app_context():
            conn = db()
            conn.execute("UPDATE users SET username='renamed',role='student',enabled=0 WHERE id='builtin-admin'")
            conn.execute("UPDATE users SET username='Admin' WHERE id=?", (user_id,))
            conn.execute("INSERT INTO login_limits VALUES('admin',5,123)")
            conn.commit()
            auth.init_db(conn)
            auth.init_db(conn)
            admin = conn.execute("SELECT username,role,enabled,revision FROM users WHERE id='builtin-admin'").fetchone()
            self.assertEqual(tuple(admin), ("admin", "admin", 1, 2))
            self.assertIsNone(conn.execute("SELECT 1 FROM login_limits WHERE name='admin'").fetchone())
            rows = conn.execute("SELECT actor,user_id,reason FROM audits WHERE action='迁移保留用户名'")
            self.assertEqual([tuple(row) for row in rows], [("系统", user_id, "admin → admin_previous2")])
        self.request(legacy, "GET", "/users/me", status=401)
        profile = self.request(legacy, "POST", "/auth/login",
                               data={"username": "admin_previous2", "password": "test-password"})
        self.assertEqual((profile["id"], profile["role"]), (user_id, "student"))

    def test_stale_tab_cannot_update_another_account(self):
        path = "/users/me"
        user = self.request(self.teacher, "GET", path)
        self.request(self.teacher, "PATCH", path, data={"nickname": "另一账号"},
                     headers={"X-CodeLab-User": "builtin-admin"}, status=409)
        current = self.request(self.teacher, "GET", path, headers={"X-CodeLab-User": user["id"]})
        self.assertEqual(current, user)

    def test_create_user_command_commits_role_and_reports_duplicate(self):
        runner = self.app.test_cli_runner()
        args = ["create-user", "Staff_1", "--nickname", "助教", "--role", "teacher", "--password", "test-password"]
        result = runner.invoke(args=args)
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("staff_1 (teacher)", result.output)
        duplicate = runner.invoke(args=args)
        self.assertEqual(duplicate.exit_code, 1)
        self.assertIn("用户名已被使用", duplicate.output)
        user = self.request(self.client, "POST", "/auth/login",
                            data={"username": "staff_1", "password": "test-password"})
        self.assertEqual((user["nickname"], user["role"]), ("助教", "teacher"))
