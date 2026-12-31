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
