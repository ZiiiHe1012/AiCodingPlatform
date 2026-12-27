from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from backend import evaluation, grading, model_client
from test.support import ApiTestCase


class GradeReleaseTests(ApiTestCase):
    def test_final_submission_is_scored_and_visible_only_after_release(self):
        admin = self.login_builtin("builtin-admin")
        self.request(admin, "PUT", "/settings/ai", data={
            "url": "https://model.invalid/chat/completions", "name": "test-grader", "clear_key": True,
        })
        student, student_id = self.student("grade_student")
        room = self.request(self.teacher, "POST", "/classes", data={"name": "评分班"}, status=201)
        self.request(student, "POST", "/classes/join", data={"code": room["code"]})
        now = datetime.now(timezone.utc)
        deadline = (now + timedelta(hours=1)).isoformat(timespec="milliseconds")
        exam = self.request(self.teacher, "POST", "/exams", status=201, data={
            "title": "工程考试评分", "classId": room["id"], "start": (now - timedelta(minutes=5)).isoformat(),
            "end": deadline, "problemIds": ["E1002@v2.0", "E1001"], "weights": [50, 50],
        })
        exam_path = f"/exams/{exam['id']}"
        self.request(self.teacher, "POST", exam_path + "/publish", data={})
        lease = self.request(student, "POST", exam_path + "/sessions", data={"client_id": "grade-editor"})
        headers = {"X-Exam-Session": lease["session_id"]}
        source = "app/payments.py"
        self.request(student, "PUT", f"/drafts/{student_id}:{exam['id']}:E1002", headers=headers, data={
            "version": 0, "activeFile": source, "files": {source: "def total(items):\n    return sum(items)\n"},
        })
        receipt = self.request(student, "POST", exam_path + "/answer-sheet", headers=headers, status=201)
        report = f"/submissions/{receipt['submissions']['E1002']}/report"

        rubric = self.request(student, "GET", "/grading/rubric")
        self.assertEqual(rubric["criteria"], grading.CRITERIA)
        self.assertEqual(rubric["version"], grading.RUBRIC_VERSION)
        def mark(score, reason):
            return {"file": source, "line": 2, "quote": "return sum(items)", "score": score, "reason": reason}

        model_reply = {"dimensions": [
            {"id": "D3", "criteria": {
                "clarity": mark(75, "求和意图清楚，但金额单位不明。"),
                "structure": mark(50, "聚合步骤直接，尚未与订单处理衔接。"),
                "maintenance": mark(75, "复用内置求和，未说明输入约束。"),
            }, "suggestion": "标明金额单位和输入类型。"},
            {"id": "D4", "criteria": {
                "interfaces": mark(25, "只返回合计，未遵循回调接口。"),
                "state": {"score": 0, "reason": "未处理订单状态和回滚。"},
                "efficiency": mark(50, "合计只扫描一次，但未涉及重复请求的成本。"),
            }, "suggestion": "通过支付事件标识处理重试。"},
            *[{"id": dim, "criteria": {k: {"score": 0, "reason": "未提交相关材料。"}
                                       for k in grading.CRITERIA[dim]}, "suggestion": advice}
              for dim, advice in [("D5", "补充重投用例。"), ("D6", "解释库存扣减的并发策略。")]],
        ]}
        with self.app.app_context(), patch.object(grading, "sandbox", return_value={"code": 1, "output": ""}), \
                patch.object(model_client, "chat", return_value=(model_reply, 100)) as model:
            self.assertTrue(evaluation.work_once())
            model.assert_called_once()

        scored = self.request(self.teacher, "GET", report)
        self.assertEqual(scored["status"], "COMPLETED")
        self.assertEqual(scored["grading_method"], "hybrid")
        self.assertEqual([dim["score"] for dim in scored["dimensions"]], [0, 0, 65, 22.5, 0, 0])
        self.assertEqual(scored["score"], 12)
        grade, = self.request(self.teacher, "GET", exam_path + "/grades")["items"]
        self.assertEqual(grade["submissions"][0]["title"], exam["snapshots"][0]["title"])
        self.assertEqual(grade["score"], 6)
        private = self.request(student, "GET", report)
        self.assertFalse(private["score_visible"])
        self.assertIsNone(private["score"])
        self.assertIsNone(private["exam_result"])
        self.assertEqual(private["dimensions"], [])
        self.assertIsNone(self.request(student, "GET", "/submissions?view=summary")[0]["scores"])

        with patch("backend.assessments.now", return_value=deadline):
            self.request(self.teacher, "POST", exam_path + "/grades/publish", data={})
        released = self.request(student, "GET", report)
        self.assertTrue(released["score_visible"])
        self.assertEqual(released["exam_result"], {"score": grade["score"], "weight": 50, "answered": 1, "total": 2})
        self.assertEqual(released["score"], scored["score"])
        self.assertEqual(released["dimensions"], scored["dimensions"])
        self.assertEqual(self.request(student, "GET", "/submissions?view=summary")[0]["scores"],
                         [0, 0, 65, 22.5, 0, 0])
