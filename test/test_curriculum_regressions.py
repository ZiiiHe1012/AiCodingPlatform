from test.support import ApiTestCase


class CatalogDeliveryTests(ApiTestCase):

    def test_marker_lab_requires_all_three_evidence_sections_before_grading(self):
        reader, _ = self.student("marker_student")
        problem = self.request(reader, "GET", "/problems/E1013")
        self.assertEqual(problem["entryFile"], "marklab/registry.py")
        text = "独立分析继承树中标记的来源和生效次序。"
        sections = [f"## {label}\n{text}" for label in ("独立诊断", "方案取舍", "验证证据")]
        for count, status in ((2, 422), (3, 202)):
            data = {"files": problem["files"], "problem_version_id": problem["problem_version_id"],
                    "explanation": "\n".join(sections[:count])}
            self.request(reader, "POST", "/submissions", data=data, status=status,
                         headers={"Idempotency-Key": "marker-evidence"})

    def test_course_project_preserves_human_review_metadata_in_public_export(self):
        from backend.packages import inspect_package

        reader, _ = self.student("course_export")
        project = self.request(reader, "GET", "/problems/E1014")
        self.assertTrue(project["requiresHumanReview"])
        url = f"/api/v1/problem-versions/{project['problem_version_id']}/package"
        with reader.get(url) as response:
            self.assertEqual(response.status_code, 200)
            package, warnings = inspect_package(response.data)
        self.assertTrue(package["project"]["requiresHumanReview"])
        self.assertEqual(package["project"]["entryFile"], project["entryFile"])
        self.assertEqual((package["private"], package["reference"]), ({}, {}))
        self.assertEqual([item["severity"] for item in warnings], ["warning"])

    def test_full_check_refuses_browser_run_for_pinned_upstream_sources(self):
        reader, _ = self.student("upstream_browser")
        data = {"problem_version_id": "E1015", "files": {"test_example.py": "pass"},
                "async": True, "browser": True}
        self.request(reader, "POST", "/runs", data=data, status=422)
        admin = self.login_builtin("builtin-admin")
        self.assertEqual(self.request(admin, "GET", "/admin/tasks")["total"], 0)

    def test_marker_checkout_draft_keeps_import_tree_when_editing_one_source(self):
        reader, uid = self.student("marker_checkout")
        project = self.request(reader, "GET", "/problems/E1015")
        entry = "src/_pytest/mark/structures.py"
        self.assertEqual(project["entryFile"], entry)
        path = f"/drafts/{uid}:practice-E1015:E1015"
        edited = project["files"][entry] + "\n# candidate notes\n"
        self.request(reader, "PUT", path, data={"baseVersion": project["version"], "version": 0,
                                                "files": {entry: edited}, "activeFile": entry})
        self.assertEqual(self.request(reader, "GET", path)["files"], {**project["files"], entry: edited})
        self.assertNotEqual(self.request(reader, "GET", "/problems/E1015")["files"][entry], edited)

    def test_sympy_checkout_can_be_summarized_without_disclosing_teacher_materials(self):
        reader, _ = self.student("sympy_catalog")
        result = self.request(reader, "GET", "/problems?q=E1016&view=summary")
        item, = result["items"]
        self.assertEqual(item["id"], "E1016")
        self.assertTrue(item["verifiedTests"])
        self.assertNotIn("files", item)
        self.assertNotIn("reference_files", item)
        self.assertNotIn("private_tests", item)
        path = "/problem-versions/" + item["problem_version_id"]
        self.request(reader, "GET", path + "/author-materials", status=403)
        self.request(reader, "GET", path + "/package?author=1", status=403)

    def test_all_upstream_tasks_keep_pinned_test_plans_separate_from_student_downloads(self):
        from backend import curriculum, grading

        seen = set()
        for project, private, reference in curriculum.projects():
            with self.subTest(project=project["id"]):
                seen.add(project["id"])
                plan = grading.parse_private_tests(private, upstream=True)
                self.assertTrue(set(plan["FAIL_TO_PASS"]).isdisjoint(plan["PASS_TO_PASS"]))
                self.assertIn(project["entryFile"], project["files"])
                self.assertTrue(project["verifiedTests"])
                self.assertTrue(project["requiresHumanReview"])
                self.assertTrue(reference)
                self.assertNotIn("cases.json", project["files"])
        self.assertEqual(seen, curriculum.UPSTREAM_IDS)
