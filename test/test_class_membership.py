from unittest.mock import patch

from werkzeug.exceptions import BadRequest

from backend import catalog
from backend.core import db
from test.support import ApiTestCase


class ClassMembershipTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.room = self.request(self.teacher, "POST", "/classes", status=201, data={"name": "工程一班"})
        self.path = "/classes/" + self.room["id"]
        self.student_client, self.student_id = self.student("roster_alice")

    def test_preview_does_not_enroll_and_repeated_join_only_shows_own_record(self):
        code = {"code": " " + self.room["code"].lower() + " "}
        preview = self.request(self.student_client, "POST", "/classes/invitations/preview", data=code)
        self.assertEqual(preview, {"class_name": self.room["name"], "teacher_nickname": self.room["teacher"]})
        self.assertEqual(self.request(self.student_client, "GET", "/classes"), [])

        other, other_id = self.student("roster_bob")
        self.request(other, "POST", "/classes/join", data=code)
        joined = self.request(self.student_client, "POST", "/classes/join", data=code)
        self.assertEqual(self.request(self.student_client, "POST", "/classes/join", data=code), joined)
        self.assertEqual((joined["code"], joined["memberCount"]), ("", 2))
        self.assertEqual([m["id"] for m in joined["members"]], [self.student_id])
        full, = self.request(self.teacher, "GET", "/classes")
        self.assertEqual(full["code"], self.room["code"])
        self.assertCountEqual([m["id"] for m in full["members"]], [self.student_id, other_id])

    def test_rotated_invitation_rejects_old_code_even_after_successful_lookup(self):
        with self.app.app_context():
            old = db().execute("SELECT * FROM classes WHERE id=?", (self.room["id"],)).fetchone()
        updated = self.request(self.teacher, "POST", self.path + "/invitation/reset")
        self.assertNotEqual(updated["code"], old["code"])
        for path in ("/classes/invitations/preview", "/classes/join"):
            self.request(self.student_client, "POST", path, data={"code": old["code"]}, status=404)
        # Replay a stale lookup to exercise the second check in the membership insert.
        with patch("backend.catalog.invited", return_value=old):
            self.request(self.student_client, "POST", "/classes/join", data={"code": old["code"]}, status=409)
        self.assertEqual(self.request(self.student_client, "GET", "/classes"), [])
        joined = self.request(self.student_client, "POST", "/classes/join", data={"code": updated["code"]})
        self.assertEqual(joined["id"], self.room["id"])

    def test_import_reports_each_invalid_line_without_partial_enrollment(self):
        path = self.path + "/members/import"
        for invalid in (None, "roster_alice", [], ["roster_alice"] * 1001):
            with self.subTest(size=len(invalid) if invalid else 0):
                self.request(self.teacher, "POST", path, data={"members": invalid}, status=400)
        _, disabled = self.student("disabled_member")
        with self.app.app_context():
            db().execute("UPDATE users SET enabled=0 WHERE id=?", (disabled,))
            db().commit()
        members = ["roster_alice", None, "a,b,c", "user, ", "missing", disabled]
        result = self.request(self.teacher, "POST", path, data={"members": members})
        self.assertEqual((result["imported"], result["duplicates"]), (0, 0))
        self.assertEqual([e["line"] for e in result["errors"]], [2, 3, 4, 5, 6])
        self.assertEqual(self.request(self.student_client, "GET", "/classes"), [])

    def test_import_deduplicates_names_and_ids_and_removal_revokes_membership(self):
        _, other_id = self.student("roster_bob")
        path = self.path + "/members/import"
        rows = {"members": [" ROSTER_ALICE, 学员 ", self.student_id, other_id]}
        result = self.request(self.teacher, "POST", path, data=rows)
        self.assertEqual(result, {"imported": 2, "duplicates": 1, "errors": []})
        retry = self.request(self.teacher, "POST", path, data=rows)
        self.assertEqual(retry, {"imported": 0, "duplicates": 3, "errors": []})
        with self.app.app_context():
            db().execute("UPDATE users SET enabled=0 WHERE id=?", (other_id,))
            db().commit()
            self.assertEqual(catalog.class_roster(self.room["id"]), [self.student_id])
        removed = self.request(self.teacher, "DELETE", self.path + "/members/" + self.student_id)
        self.assertEqual(removed, {"removed": self.student_id})
        self.assertEqual(self.request(self.student_client, "GET", "/classes"), [])

    def test_managed_class_accepts_name_or_id_but_not_an_invalid_reference(self):
        with self.teacher:
            self.request(self.teacher, "GET", "/classes")
            for ref in (self.room["id"], self.room["name"]):
                self.assertEqual(catalog.managed_class(ref)["id"], self.room["id"])
            with self.assertRaises(BadRequest):
                catalog.managed_class(None)

    def test_only_owner_or_admin_can_manage_a_class(self):
        self.request(self.student_client, "POST", "/classes", data={"name": "新班"}, status=403)
        self.request(self.student_client, "POST", self.path + "/invitation/reset", status=403)
        admin = self.login_builtin("builtin-admin")
        foreign = self.request(admin, "POST", "/classes", data={"name": "其他班"}, status=201)
        self.request(self.teacher, "PATCH", "/classes/" + foreign["id"], data={"name": "更名"}, status=404)
        renamed = self.request(admin, "PATCH", self.path, data={"name": "  工程实践  "})
        self.assertEqual(renamed["name"], "工程实践")
        self.assertEqual(self.request(self.teacher, "GET", "/classes"), [renamed])

    def test_name_conflicts_and_archiving_preserve_existing_members(self):
        self.request(self.teacher, "POST", "/classes", data={"name": self.room["name"]}, status=409)
        self.request(self.teacher, "POST", "/classes", data={"name": "二班"}, status=201)
        self.request(self.teacher, "PATCH", self.path, data={"name": "二班"}, status=409)
        self.request(self.teacher, "PATCH", self.path, data={"archived": 1}, status=400)
        code = {"code": self.room["code"]}
        self.request(self.student_client, "POST", "/classes/join", data=code)
        archived = self.request(self.teacher, "PATCH", self.path, data={"archived": True})
        self.assertTrue(archived["archived"])
        self.assertEqual((archived["name"], archived["memberCount"]), (self.room["name"], 1))
        self.request(self.teacher, "POST", self.path + "/invitation/reset", status=409)
        self.request(self.teacher, "PATCH", self.path, data={"archived": False}, status=409)
        for path in ("/classes/join", "/classes/invitations/preview"):
            self.request(self.student_client, "POST", path, data=code, status=404)
