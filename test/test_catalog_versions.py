from unittest import TestCase
from urllib.parse import urlencode

from werkzeug.exceptions import BadRequest, NotFound

from backend import catalog
from test.support import ApiTestCase


def project_data():
    return {
        "title": "Celsius 转换", "type": "需求实现", "difficulty": "简单", "stack": "Python",
        "description": "摄氏度转华氏度", "repository": "temperature", "source": "练习", "duration": 15,
        "entryFile": "temp.py", "tags": ["温度"], "requirements": ["转换数值"], "deliverables": ["代码"],
        "acceptance": [{"id": "AC1", "scenario": "冰点", "expected": "32"}],
        "commands": {"test": "python -m pytest"}, "evaluation": {"timeout": 1, "memory": 128},
        "files": {"temp.py": "def convert(c): return c",
                  "tests/test_temp.py": "from temp import convert\nassert convert(0) == 32"},
    }


class ProjectMetadataTests(TestCase):
    def test_metadata_rejects_wrong_types_instead_of_coercing_values(self):
        for field, value in (("title", 12), ("tags", ["tag", 1]), ("duration", True),
                             ("weights", [False]), ("acceptance", [1]), ("acceptance", [{"id": 1}]),
                             ("commands", {"test": []}), ("evaluation", {"memory": 512.5})):
            with self.subTest(field=field, value=value), self.assertRaises(BadRequest):
                catalog.public_metadata({field: value})

    def test_public_fields_exclude_private_notes_and_force_network_off(self):
        raw = project_data()
        raw["author_notes"] = "仅教师可见"
        raw["acceptance"][0]["solution"] = "私有解答"
        raw["commands"]["private"] = "私有命令"
        raw["evaluation"].update(network="启用", secret="私有配置")
        public = catalog.public_metadata(raw)
        self.assertNotIn("author_notes", public)
        self.assertEqual(public["acceptance"], project_data()["acceptance"])
        self.assertEqual(public["commands"], {"test": "python -m pytest", "setup": "", "start": ""})
        self.assertEqual(public["evaluation"], {"timeout": 1, "memory": 128, "network": "禁用"})
        for path in ("tests/HIDDEN/data.py", "Reference/answer.py", "src/private/cases.json", ".git/config"):
            with self.subTest(path=path), self.assertRaises(BadRequest):
                catalog.public_metadata({"files": {path: "private"}})

    def test_precheck_resource_limits_and_duplicate_acceptance_ids(self):
        for timeout, memory, valid in ((1, 128, True), (120, 1024, True), (0, 128, False),
                                       (121, 128, False), (1, 127, False), (1, 1025, False)):
            with self.subTest(timeout=timeout, memory=memory):
                raw = project_data()
                raw["evaluation"] = {"timeout": timeout, "memory": memory}
                errors = catalog.problems_with(catalog.public_metadata(raw))
                self.assertEqual([issue["field"] for issue in errors], [] if valid else ["evaluation"])
        data = catalog.public_metadata(project_data())
        data["acceptance"] *= 2
        data.update(duration=14, weights=[10] * 6)
        self.assertCountEqual([i["field"] for i in catalog.problems_with(data)], ["acceptance", "duration", "weights"])


class CatalogVersionTests(ApiTestCase):
    def post(self, path, data=None, status=200):
        return self.request(self.teacher, "POST", path, data=data or {}, status=status)

    def publish(self, ref):
        path = "/problem-versions/" + ref
        report = self.post(path + "/precheck")
        self.assertTrue(report["valid"], report["items"])
        self.assertEqual(report["validation_id"], ref)
        self.assertEqual(self.post(path + "/publish")["status"], "已发布")

    def test_bank_names_are_unique_per_owner_and_builtin_writes_require_admin(self):
        banks = self.request(self.teacher, "GET", "/banks")
        self.assertEqual(self.request(self.teacher, "GET", "/banks"), banks)
        self.assertCountEqual([b["visibility"] for b in banks], ["public", "private"])
        bank = self.post("/banks", {"name": "课堂练习"}, 201)
        for name in ("我的工程实践题库", "内置题库", bank["name"]):
            self.post("/banks", {"name": name}, 409)
        self.post("/banks", {"name": "公开", "visibility": "public"}, 400)
        self.post("/banks", {"name": "班级", "visibility": "class"}, 400)
        self.post("/problems", {"title": "题目", "bank_id": ["invalid"]}, 400)
        self.post("/problems", {"title": "题目", "bank_id": "builtin"}, 403)
        admin = self.login_builtin("builtin-admin")
        own = self.request(admin, "POST", "/banks", data={"name": bank["name"]}, status=201)
        self.assertNotEqual(own["id"], bank["id"])
        self.request(admin, "POST", "/problems", data={"title": "题目", "bank_id": bank["id"]}, status=404)
        project = self.post("/problems", {"bank": bank["name"], "title": "私有任务"}, 201)
        self.assertEqual(project["bank_id"], bank["id"])

    def test_failed_precheck_keeps_draft_and_reports_all_missing_fields(self):
        draft = self.post("/problems", {"title": "未完成"}, 201)
        path = "/problem-versions/" + draft["problem_version_id"]
        report = self.post(path + "/precheck")
        self.assertFalse(report["valid"])
        self.assertCountEqual([i["field"] for i in report["items"]], [
            "description", "stack", "repository", "source", "type", "difficulty", "requirements",
            "deliverables", "acceptance", "entryFile", "files", "commands.test",
        ])
        self.post(path + "/publish", status=409)
        self.post(path + "/unpublish", status=409)
        self.post(path + "/unknown", status=404)
        self.post("/problems/missing/versions", status=404)
        saved = self.request(self.teacher, "GET", "/problems/" + draft["id"] + "?manage=1")
        self.assertEqual(saved, draft)

    def test_class_members_only_see_published_versions_until_removed(self):
        room = self.post("/classes", {"name": "实验班"}, 201)
        bank = self.post("/banks", {"name": "课程题", "visibility": "class", "class_id": room["id"]}, 201)
        student, user_id = self.student("catalog_reader")
        self.request(student, "POST", "/classes/join", data={"code": room["code"]})
        self.assertIn(bank, self.request(student, "GET", "/banks"))
        first = self.post("/problems", {**project_data(), "bank_id": bank["id"]}, 201)
        detail = "/problems/" + first["id"]
        versions = detail + "/versions"
        self.request(student, "GET", detail + "?manage=1", status=404)
        self.request(student, "POST", versions, data={"title": "覆盖"}, status=404)
        self.publish(first["problem_version_id"])
        second = self.post(versions, {"version": "v1.0", "title": "新版"}, 201)
        self.post(versions, {"version": "v1.0", "title": "过期修改"}, 409)
        self.assertEqual(self.request(student, "GET", detail + "?manage=1")["title"], first["title"])
        self.request(student, "GET", detail + "?version=v2.0", status=404)
        self.publish(second["problem_version_id"])
        self.assertEqual(self.request(student, "GET", detail)["title"], "新版")
        self.request(student, "GET", detail + "@v1.0", status=404)
        old = self.request(self.teacher, "GET", detail + "@v1.0?manage=1")
        self.assertEqual(old, {**first, "status": "已下架"})
        self.request(self.teacher, "DELETE", f"/classes/{room['id']}/members/{user_id}")
        self.assertNotIn(bank, self.request(student, "GET", "/banks"))
        self.request(student, "GET", detail, status=404)

    def test_problem_lookup_skips_drafts_and_returns_empty_hidden_tests_for_public_only_tasks(self):
        first = self.post("/problems", project_data(), 201)
        self.publish(first["problem_version_id"])
        project_id = first["id"]
        self.post(f"/problems/{project_id}/versions", {"title": "新草稿"}, 201)
        with self.teacher:
            visible = self.request(self.teacher, "GET", "/problems/" + project_id)
            self.assertEqual(catalog.get_problem(project_id), visible)
            with self.assertRaises(NotFound):
                catalog.get_problem(project_id, "v2.0")
            self.assertEqual(catalog.get_private_tests(project_id, "v1.0"), {})
            self.assertEqual(catalog.get_private_tests(project_id, "missing"), {})

    def test_prechecking_again_does_not_reopen_published_or_retired_versions(self):
        draft = self.post("/problems", project_data(), 201)
        ref = draft["problem_version_id"]
        self.publish(ref)
        path = "/problem-versions/" + ref
        self.assertTrue(self.post(path + "/precheck")["valid"])
        self.post(path + "/publish", status=409)
        self.post(path + "/unpublish", {"reason": "  "}, 400)
        retired = self.post(path + "/unpublish", {"reason": "课程结束"})
        self.assertEqual(retired["status"], "已下架")
        self.assertTrue(self.post(path + "/precheck")["valid"])
        self.post(path + "/publish", status=409)
        self.request(self.teacher, "GET", "/problems/" + ref, status=404)

    def test_project_filters_apply_after_selecting_latest_visible_version(self):
        draft = self.post("/problems", project_data(), 201)
        self.publish(draft["problem_version_id"])
        self.post(f"/problems/{draft['id']}/versions", {"title": "修订题目"}, 201)
        filters = {"keyword": "CELSIUS", "type": "需求实现", "difficulty": "简单", "stack": "Python",
                   "tag": "温度", "bank": draft["bank"], "status": "已发布", "completion_status": "未开始",
                   "solved": "false"}

        def search(**overrides):
            query = urlencode({**filters, **overrides})
            return self.request(self.teacher, "GET", "/problems?" + query)

        published, = search()["items"]
        self.assertEqual(published["problem_version_id"], draft["problem_version_id"])
        self.assertEqual(search(manage=1)["total"], 0)
        latest, = search(manage=1, keyword="修订", status="草稿", bank=draft["bank_id"])["items"]
        self.assertEqual(latest["version"], "v2.0")
        for field, value in (("tag", "热"), ("solved", "true"), ("stack", "Java"), ("completion_status", "进行中")):
            with self.subTest(field=field):
                self.assertEqual(search(**{field: value})["total"], 0)
        for query in ("solved=1", "completion_status=unknown"):
            self.request(self.teacher, "GET", "/problems?" + query, status=400)

    def test_malformed_author_materials_never_create_a_version(self):
        bad = {"title": "错误题目", "author_materials": {}}
        self.post("/problems", bad, 422)
        first = self.post("/problems", project_data(), 201)
        path = "/problems/" + first["id"] + "/versions"
        self.post(path, bad, 422)
        second = self.post(path, {"title": "有效题目"}, 201)
        self.assertEqual(second["version"], "v2.0")
        result = self.request(self.teacher, "GET", "/problems?manage=1&q=错误题目")
        self.assertEqual(result["total"], 0)
