from unittest.mock import patch

from werkzeug.exceptions import Conflict

from backend import auth, catalog
from backend.core import db
from test.support import ApiTestCase


class AccountAdminTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.admin = self.login_builtin("builtin-admin")
        self.member, self.user_id = self.student("course_member")
        self.path = f"/admin/users/{self.user_id}"
        self.login = {"username": "course_member", "password": "test-password"}

    def audits(self):
        return self.request(self.admin, "GET", "/admin/audits")["items"]

    def account_state(self):
        with self.app.app_context():
            row = db().execute("SELECT role,enabled,revision FROM users WHERE id=?", (self.user_id,)).fetchone()
            return tuple(row)

    def seed_keys(self):
        # The original account schema predates the API for issuing keys.
        with self.app.app_context():
            db().executemany("INSERT INTO access_keys(id,user_id) VALUES(?,?)", [
                ("first", self.user_id), ("second", self.user_id), ("teacher", "builtin-teacher"),
            ])
            db().commit()

    def active_keys(self):
        with self.app.app_context():
            return {row["id"] for row in db().execute("SELECT id FROM access_keys WHERE revoked=0")}

    def test_only_admin_can_list_accounts_read_audits_or_grant_roles(self):
        for client, status in ((self.client, 401), (self.member, 403), (self.teacher, 403)):
            with self.subTest(status=status, client=client):
                for path in ("/admin/users", "/admin/audits"):
                    self.request(client, "GET", path, status=status)
                self.request(client, "PATCH", self.path + "/role", status=status,
                             data={"role": "admin", "reason": "申请管理权限"})
                self.request(client, "PATCH", self.path + "/status", status=status,
                             data={"enabled": False, "reason": "停用"})
        self.assertEqual(self.account_state(), ("student", 1, 1))
        self.assertEqual(self.audits(), [])

    def test_invalid_authorization_header_never_falls_back_to_admin_cookie(self):
        self.request(self.admin, "GET", "/admin/users", headers={"Authorization": "invalid"}, status=401)
        self.request(self.admin, "GET", "/admin/users")

    def test_user_search_filters_before_pagination_and_returns_public_fields(self):
        self.request(self.member, "PATCH", "/users/me", data={"nickname": "课程学员"})
        self.student("course_alice")
        for query in (self.user_id, "课程学员", "MEMBER"):
            with self.subTest(query=query):
                page = self.request(self.admin, "GET", "/admin/users?q=" + query)
                self.assertEqual(page, {"total": 1, "page": 1, "page_size": 20, "items": [{
                    "id": self.user_id, "username": "course_member", "nickname": "课程学员",
                    "name": "课程学员", "role": "student", "enabled": True,
                }]})
                self.assertIs(page["items"][0]["enabled"], True)
        for number, expected in ((1, ["course_alice"]), (2, ["course_member"]), (3, [])):
            page = self.request(self.admin, "GET", f"/admin/users?q=course&page={number}&page_size=1")
            self.assertEqual((page["total"], page["page"], page["page_size"]), (2, number, 1))
            self.assertEqual([user["username"] for user in page["items"]], expected)

    def test_users_and_audits_validate_page_numbers_and_sizes(self):
        for path in ("/admin/users", "/admin/audits"):
            for invalid in ("page=0", "page=-1", "page=abc", "page_size=0", "page_size=101", "page_size=1.5"):
                with self.subTest(path=path, query=invalid):
                    self.request(self.admin, "GET", path + "?" + invalid, status=400)
            page = self.request(self.admin, "GET", path + "?page_size=100")
            self.assertEqual(page["page_size"], 100)

    def test_rejected_changes_leave_account_and_audits_untouched(self):
        for reason in (None, 123, "  ", "字" * 1001):
            with self.subTest(reason=reason):
                self.request(self.admin, "PATCH", self.path + "/role", status=400,
                             data={"role": "teacher", "reason": reason})
        for attribute, fields in (("role", {"role": "owner"}), ("status", {"enabled": 0}),
                                  ("status", {"enabled": "false"}), ("nickname", {"role": "teacher"})):
            with self.subTest(attribute=attribute, fields=fields):
                self.request(self.admin, "PATCH", self.path + "/" + attribute, status=400,
                             data={**fields, "reason": "调整"})
        self.request(self.admin, "PATCH", "/admin/users/missing/role", status=404,
                     data={"role": "admin", "reason": "调整"})
        self.assertEqual(self.account_state(), ("student", 1, 1))
        self.assertEqual(self.audits(), [])

    def test_builtin_roles_and_status_are_fixed(self):
        for user_id in auth.BUILTIN_ACCOUNTS:
            with self.subTest(user_id=user_id):
                path = f"/admin/users/{user_id}"
                self.request(self.admin, "PATCH", path + "/role", status=409,
                             data={"role": "student", "reason": "降级"})
                self.request(self.admin, "PATCH", path + "/status", status=409,
                             data={"enabled": False, "reason": "停用"})
        self.assertEqual(self.request(self.teacher, "GET", "/users/me")["role"], "teacher")
        self.assertEqual(self.audits(), [])

    def test_last_enabled_admin_cannot_be_demoted_or_disabled(self):
        # Simulate a legacy database where the built-in administrator is disabled.
        with self.app.app_context():
            db().execute("UPDATE users SET enabled=0 WHERE id='builtin-admin'")
            db().execute("UPDATE users SET role='admin' WHERE id=?", (self.user_id,))
            db().commit()
        self.request(self.member, "PATCH", self.path + "/role", status=409,
                     data={"role": "teacher", "reason": "降级"})
        self.request(self.member, "PATCH", self.path + "/status", status=409,
                     data={"enabled": False, "reason": "停用"})
        self.assertEqual(self.account_state(), ("admin", 1, 1))
        self.assertEqual(self.request(self.member, "GET", "/admin/audits")["total"], 0)

    def test_repeating_current_values_preserves_session_revision_and_keys(self):
        self.seed_keys()
        for attribute, fields in (("role", {"role": "student"}), ("status", {"enabled": True})):
            result = self.request(self.admin, "PATCH", self.path + "/" + attribute,
                                  data={**fields, "reason": "无需变化"})
            self.assertEqual(result, {"id": self.user_id, **fields})
        self.assertEqual(self.account_state(), ("student", 1, 1))
        self.assertEqual(self.active_keys(), {"first", "second", "teacher"})
        self.request(self.member, "GET", "/users/me")
        self.assertEqual(self.audits(), [])

    def test_role_changes_require_fresh_login_and_revoke_only_target_keys(self):
        self.seed_keys()
        for revision, role in enumerate(("admin", "teacher", "student"), start=2):
            with self.subTest(role=role):
                result = self.request(self.admin, "PATCH", self.path + "/role",
                                      data={"role": role, "reason": "课程分工"})
                self.assertEqual(result, {"id": self.user_id, "role": role})
                self.assertEqual(self.account_state(), (role, 1, revision))
                self.assertEqual(self.active_keys(), {"teacher"})
                self.request(self.member, "GET", "/users/me", status=401)
                user = self.request(self.member, "POST", "/auth/login", data=self.login)
                self.assertEqual(user["role"], role)
                self.request(self.member, "GET", "/admin/users", status=200 if role == "admin" else 403)
        self.assertEqual(len(self.audits()), 3)

    def test_reenabling_does_not_restore_old_sessions_or_keys(self):
        self.seed_keys()
        for enabled in (False, True):
            result = self.request(self.admin, "PATCH", self.path + "/status",
                                  data={"enabled": enabled, "reason": "课程调整"})
            self.assertEqual(result["id"], self.user_id)
            self.assertIs(result["enabled"], enabled)
            self.assertEqual(self.active_keys(), {"teacher"})
            self.request(self.member, "GET", "/users/me", status=401)
            self.request(self.client, "POST", "/auth/login", data=self.login, status=200 if enabled else 401)
        self.assertEqual(self.account_state(), ("student", 1, 3))

    @patch("backend.core.now", return_value="2026-01-01T00:00:00.000+00:00")
    def test_audit_pages_show_latest_change_first_even_with_identical_timestamps(self, now):
        self.request(self.admin, "PATCH", self.path + "/role", data={"role": "teacher", "reason": "  任课  "})
        self.request(self.admin, "PATCH", self.path + "/status", data={"enabled": False, "reason": "休假"})
        reasons = ("enabled 1 → False。休假", "role student → teacher。任课")
        ids = set()
        for page, reason in enumerate(reasons, start=1):
            result = self.request(self.admin, "GET", f"/admin/audits?page={page}&page_size=1")
            self.assertEqual(result["total"], 2)
            event, = result["items"]
            ids.add(event["id"])
            self.assertEqual(event["time"], now.return_value)
            self.assertEqual(event["action"], "变更用户权限")
            self.assertEqual(event["actor"], auth.BUILTIN_ACCOUNTS["builtin-admin"][2])
            self.assertEqual(event["reason"], f"{self.user_id} {reason}")
        self.assertEqual(len(ids), 2)

    def test_failed_audit_rolls_back_role_revision_and_key_revocation(self):
        self.seed_keys()
        with patch("backend.catalog.audit", side_effect=Conflict("审计写入失败")) as audit:
            self.request(self.admin, "PATCH", self.path + "/role", status=409,
                         data={"role": "teacher", "reason": "任课"})
            audit.assert_called_once()
        self.assertEqual(self.account_state(), ("student", 1, 1))
        self.assertEqual(self.active_keys(), {"first", "second", "teacher"})
        self.request(self.member, "GET", "/users/me")
        self.assertEqual(self.audits(), [])

    def test_reserving_an_existing_write_transaction_keeps_changes_rollbackable(self):
        with self.app.app_context():
            conn = db()
            catalog.reserve_write()
            self.assertTrue(conn.in_transaction)
            conn.execute("UPDATE users SET enabled=0 WHERE id=?", (self.user_id,))
            catalog.reserve_write()
            conn.rollback()
        self.assertEqual(self.account_state(), ("student", 1, 1))

    def test_password_change_revokes_keys_and_audits_the_affected_account(self):
        self.seed_keys()
        self.request(self.member, "POST", "/users/me/password",
                     data={"old_password": self.login["password"], "new_password": "changed-password"})
        self.assertEqual(self.active_keys(), {"teacher"})
        event, = self.audits()
        self.assertEqual((event["action"], event["actor"]), ("修改密码", "course_member"))
        self.assertEqual(event["reason"], "旧会话和 API 凭证已失效")

    def test_repairing_builtin_account_revokes_only_its_keys(self):
        self.seed_keys()
        with self.app.app_context():
            conn = db()
            conn.execute("UPDATE users SET role='student' WHERE id='builtin-teacher'")
            conn.commit()
            auth.init_db(conn)
        self.assertEqual(self.active_keys(), {"first", "second"})
        self.request(self.teacher, "GET", "/users/me", status=401)
        teacher = self.login_builtin("builtin-teacher")
        self.assertEqual(self.request(teacher, "GET", "/users/me")["role"], "teacher")
