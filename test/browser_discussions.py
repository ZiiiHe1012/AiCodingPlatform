from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from playwright.sync_api import expect

from backend import evaluation
from backend.auth import BUILTIN_ACCOUNTS
from backend.core import db, now
from test.browser_flow import BrowserTestCase


class DiscussionBrowserTests(BrowserTestCase):
    def setUp(self):
        super().setUp()
        self.room = self.request(self.teacher, "POST", "/classes", data={"name": "软件工程实验班"}, status=201)
        self.board = "/classes/" + self.room["id"] + "/discussions"
        self.request(self.student_client, "POST", "/classes/join", data={"code": self.room["code"]})
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))

    def open(self, path, teacher=False):
        user, password = BUILTIN_ACCOUNTS["builtin-teacher"][:2] if teacher else (self.username, "test-password")
        response = self.page.request.post(self.origin + "/api/v1/auth/login", data={"username": user, "password": password})
        self.assertTrue(response.ok)
        self.page.goto(self.origin + path)
        return self.page

    def test_practice_link_markdown_reply_and_accept(self):
        page = self.open("/workspace/E1002")
        link = page.get_by_role("link", name="本班讨论 · 0")
        expect(link).to_have_attribute("target", "_blank")
        with page.expect_popup() as popup:
            link.click()
        board = popup.value
        board.on("pageerror", lambda error: self.errors.append(str(error)))
        board.get_by_role("button", name="发布讨论").click()
        dialog = board.get_by_role("dialog")
        expect(dialog).to_contain_text("E1002")
        dialog.get_by_placeholder("一句话说清你的问题或想法").fill("怎么验证幂等性？")
        dialog.locator("textarea").fill("**付款**\n\n<img src=x onerror=alert(1)>\n\n```python\ndef pay():\n    return 1\n```")
        dialog.get_by_role("button", name="发布", exact=True).click()
        expect(board.locator(".question strong", has_text="付款")).to_be_visible()
        expect(board.locator(".question img")).to_have_count(0)
        expect(board.locator(".token-keyword").first).to_be_visible()
        expect(board.get_by_role("button", name="复制代码")).to_be_visible()
        expect(board.locator(".question .links")).to_contain_text("E1002")
        topic = board.url.split("?")[0].removeprefix(self.origin)
        self.request(self.teacher, "POST", topic + "/replies", data={"content": "模拟同一事件再次送达。"}, status=201)
        board.reload()
        expect(board.get_by_text("教师解答")).to_be_visible()
        board.get_by_role("button", name="采纳回复").click()
        expect(board.locator(".accepted")).to_contain_text("已采纳")
        board.get_by_role("button", name="回复", exact=True).click()
        board.get_by_label("回复内容").fill("已解决。")
        board.get_by_role("button", name="发布回复").click()
        expect(board.locator(".answer .parent")).to_be_visible()
        board.get_by_role("link", name="返回班级讨论").click()
        expect(board.locator(".topic")).to_contain_text("已解决")
        expect(board.locator(".topic")).to_contain_text("2条回复")
        board.close()
        page.bring_to_front()
        page.evaluate("window.dispatchEvent(new Event('focus'))")
        expect(page.get_by_role("link", name="本班讨论 · 1")).to_be_visible()
        expect(page.locator(".monaco-editor").first).to_be_visible()
        self.assertEqual(self.errors, [])

    def test_mobile_moderation_unread_and_removal(self):
        topic = self.request(self.student_client, "POST", self.board, status=201,
                             data={"title": "浏览器测试运行环境", "content": "需要哪些浏览器？\n\n### 准备工作", "category": "经验分享"})
        page = self.open("/classes", teacher=True)
        page.set_viewport_size({"width": 390, "height": 844})
        expect(page.get_by_label("有新讨论")).to_be_visible()
        page.get_by_role("button", name="班级讨论").click()
        expect(page.locator(".topic p")).to_have_text("需要哪些浏览器？ 准备工作")
        page.get_by_label("搜索班级讨论").fill("运行环境")
        page.locator(".topic").click()
        page.get_by_role("button", name="管理讨论").click()
        page.get_by_text("置顶讨论", exact=True).click()
        expect(page.locator(".context")).to_contain_text("置顶")
        page.get_by_role("button", name="管理讨论").click()
        page.get_by_text("关闭讨论", exact=True).click()
        expect(page.get_by_label("回复内容")).to_have_count(0)
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        page.get_by_role("link", name="返回班级讨论").click()
        expect(page.locator(".topic")).to_contain_text("已关闭")
        expect(page.get_by_label("搜索班级讨论")).to_have_value("运行环境")
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        page.get_by_role("button", name="班级成员").click()
        expect(page.get_by_label("有新讨论")).to_have_count(0)
        self.request(self.teacher, "DELETE", self.board + "/" + topic["id"])
        page.get_by_role("button", name="班级讨论").click()
        expect(page.locator(".el-empty")).to_be_visible()
        self.assertEqual(self.errors, [])

    def test_open_board_switches_to_exam_notices_at_start(self):
        self.request(self.teacher, "POST", self.board, data={"title": "课后讨论", "content": "补充示例",
                     "category": "题目答疑"}, status=201)
        start = datetime.now(timezone.utc) + timedelta(seconds=30)
        exam = self.request(self.teacher, "POST", "/exams", status=201, data={
            "title": "随堂小测", "classId": self.room["id"], "problemIds": ["E1002"], "weights": [100],
            "start": start.isoformat(), "end": (start + timedelta(hours=1)).isoformat(), "status": "已发布"})
        self.request(self.teacher, "POST", self.board, status=201, data={
            "title": "考场提醒", "content": "请按时交卷", "category": "考试通知", "examId": exam["id"]})
        self.page.clock.install()
        page = self.open("/classes?room=" + self.room["id"] + "&tab=discussion")
        expect(page.locator(".topic")).to_have_count(2)
        page.get_by_role("button", name="发布讨论").click()
        with self.app.app_context():
            db().execute("UPDATE exams SET start=? WHERE id=?", (now(), exam["id"]))
            db().commit()
        page.clock.fast_forward(31000)
        expect(page.locator(".notice")).to_contain_text("仅显示本场教师通知")
        expect(page.locator(".topic")).to_have_count(1)
        expect(page.locator(".topic")).to_contain_text("考场提醒")
        expect(page.get_by_role("dialog")).to_have_count(0)
        expect(page.get_by_role("button", name="发布讨论")).to_have_count(0)
        page.locator(".topic").click()
        expect(page.locator(".question")).to_contain_text("请按时交卷")
        expect(page.locator(".respond")).to_have_count(0)
        self.assertEqual(self.errors, [])

    def test_released_report_links_to_only_its_problem_and_exam(self):
        student = self.student_client
        start = datetime.now(timezone.utc)
        eid = self.request(self.teacher, "POST", "/exams", status=201, data={
            "title": "课程小测", "classId": self.room["id"], "problemIds": ["E1002"], "weights": [100],
            "start": start.isoformat(), "end": (start + timedelta(hours=1)).isoformat(), "status": "已发布",
        })["id"]
        lease = self.request(student, "POST", f"/exams/{eid}/sessions", data={"client_id": "review"})
        headers = {"X-Exam-Session": lease["session_id"]}
        self.request(student, "PUT", f"/drafts/{self.student_id}:{eid}:E1002", headers=headers,
                     data={"version": 0, "activeFile": "app/payments.py", "files": {"app/payments.py": "pass"}})
        sheet = self.request(student, "POST", f"/exams/{eid}/answer-sheet", headers=headers, status=201)
        sid = sheet["submissions"]["E1002"]
        with self.app.app_context(), patch.object(evaluation, "_grade", return_value=("review", {}, "待复核")):
            self.assertTrue(evaluation.work_once())
            db().execute("UPDATE exams SET end=? WHERE id=?", (now(), eid))
            db().commit()
        self.request(self.teacher, "POST", f"/submissions/{sid}/adjustments",
                     data={"reason": "评分完成", "grade_version": 1, "dimensions": [80] * 6})
        page = self.open("/reports/" + sid)
        expect(page.locator(".report-overview")).to_contain_text("成绩尚未发布")
        expect(page.locator(".problem-discussion")).to_have_count(0)
        self.request(self.teacher, "POST", f"/exams/{eid}/grades/publish", data={})
        self.request(self.teacher, "POST", self.board, data={"title": "课堂讲解", "category": "考试复盘",
                     "content": "重放事件的设计", "examId": eid, "problemId": "E1002"}, status=201)
        page.reload()
        page.get_by_role("link", name="本班讨论 · 1").click()
        expect(page.locator(".focus-row")).to_contain_text("课程小测")
        expect(page.locator(".topic")).to_contain_text("课堂讲解")
        self.assertEqual(self.errors, [])
