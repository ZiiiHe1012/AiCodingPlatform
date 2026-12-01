from test.support import ApiTestCase


class AccountTests(ApiTestCase):
    def test_student_can_sign_back_in_after_logout_only_with_the_correct_password(self):
        student, user_id = self.student("returning_student")
        self.request(student, "POST", "/auth/logout")
        self.request(student, "GET", "/users/me", status=401)
        self.request(student, "POST", "/auth/login", status=401,
                     data={"username": "returning_student", "password": "wrong-password"})
        self.request(student, "GET", "/users/me", status=401)

        self.request(student, "POST", "/auth/login",
                     data={"username": "returning_student", "password": "test-password"})
        profile = self.request(student, "GET", "/users/me")
        self.assertEqual((profile["id"], profile["role"]), (user_id, "student"))

    def test_teacher_and_admin_can_change_the_step_limit_and_only_admin_can_list_users(self):
        student, _ = self.student("role_student")
        admin = self.login_builtin("builtin-admin")
        setting = "/settings/agent-workflow"
        self.assertIsNone(self.request(self.teacher, "GET", setting)["max_steps"])
        self.request(self.teacher, "PUT", setting, data={"max_steps": 3})
        self.request(student, "PUT", setting, data={"max_steps": 1}, status=403)
        self.assertEqual(self.request(admin, "GET", setting)["max_steps"], 3)
        self.request(admin, "PUT", setting, data={"max_steps": None})
        self.assertIsNone(self.request(self.teacher, "GET", setting)["max_steps"])

        self.request(self.teacher, "GET", "/admin/users", status=403)
        users = self.request(admin, "GET", "/admin/users")["items"]
        roles = {user["username"]: user["role"] for user in users}
        self.assertEqual({name: roles[name] for name in ("role_student", "teacher", "admin")},
                         {"role_student": "student", "teacher": "teacher", "admin": "admin"})
