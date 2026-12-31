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
