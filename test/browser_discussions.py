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
        expect(dialog.get_by_role("combobox")).to_have_count(0)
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
        board.get_by_role("button", name="查看已采纳回复").click()
        expect(board.locator(".accepted")).to_be_focused()
        board.get_by_role("button", name="回复", exact=True).click()
        board.get_by_label("回复内容").fill("已解决。")
        board.get_by_role("link", name="返回班级讨论").click()
        board.get_by_role("button", name="继续编辑").click()
        expect(board.get_by_label("回复内容")).to_have_value("已解决。")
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

    def test_compact_navigation_keeps_bank_and_mock_reachable(self):
        page = self.open("/problems")
        nav = page.locator(".sidebar")
        expect(nav.locator('a[href="/mock"], a[href="/banks"]')).to_have_count(0)
        page.get_by_role("button", name="管理我的题库").click()
        expect(nav.locator('a[href="/problems"]')).to_have_attribute("aria-current", "page")
        nav.get_by_role("link", name="考试中心").click()
        page.get_by_role("button", name="创建个人模拟").click()
        expect(nav.locator('a[href="/exams"]')).to_have_attribute("aria-current", "page")
        page.get_by_role("button", name="前往我的题库").click()
        expect(page.get_by_role("heading", name="题库管理")).to_be_visible()
        self.assertEqual(self.errors, [])

    def test_solution_tab_preserves_work_and_report_opens_the_same_problem(self):
        page = self.open("/workspace/E1002")
        editor = page.get_by_label("项目文件编辑器")
        editor.locator(".view-lines").click()
        page.keyboard.press("ControlOrMeta+a")
        page.keyboard.insert_text("print('draft')")
        page.set_viewport_size({"width": 980, "height": 800})
        tabs = page.locator(".statement-pane .work-tabs")
        self.assertTrue(tabs.evaluate("e => e.scrollWidth <= e.clientWidth"))
        page.get_by_role("button", name="参考题解").click()
        expect(page.locator(".solution")).to_contain_text("幂等")
        expect(page.locator(".solution").get_by_role("button", name="复制代码")).to_be_visible()
        page.get_by_role("button", name="项目任务").click()
        expect(editor.locator(".view-lines")).to_contain_text("draft")
        page.get_by_role("button", name="提交项目").click()
        expect(page.locator(".report-overview")).to_contain_text("订单回调")
        page.get_by_role("button", name="参考题解").click()
        expect(page.locator(".solution")).to_contain_text("易错点")
        page.get_by_role("button", name="继续本题").click()
        expect(editor.locator(".view-lines")).to_contain_text("draft")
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

    def test_direct_board_keeps_filters_and_new_page_starts_at_first_topic(self):
        for i in range(31):
            self.request(self.student_client, "POST", self.board, status=201, data={
                "title": f"练习心得 {i:02}", "content": "测试驱动开发", "category": "经验分享"})
        page = self.open("/classes?tab=discussion")
        page.set_viewport_size({"width": 375, "height": 700})
        page.get_by_label("搜索班级讨论").fill("练习心得")
        page.get_by_role("button", name="全部讨论", exact=True).click()
        page.get_by_role("menuitem", name="经验分享", exact=True).click()
        page.locator(".el-pagination .btn-next").click()
        first = page.locator(".topic").first
        expect(first).to_contain_text("练习心得 15")
        expect(first).to_be_in_viewport(ratio=1)
        first.click()
        page.get_by_role("link", name="返回班级讨论").click()
        expect(page.get_by_label("搜索班级讨论")).to_have_value("练习心得")
        expect(first).to_contain_text("练习心得 15")
        expect(page.get_by_role("button", name="经验分享", exact=True)).to_be_visible()
        page.get_by_role("button", name="发布讨论").click()
        expect(page.get_by_role("dialog")).to_contain_text("经验分享")
        page.get_by_role("dialog").locator("textarea").fill("还没有写完")
        self.assertTrue(page.evaluate("!window.dispatchEvent(new Event('beforeunload', {cancelable:true}))"))
        self.assertEqual(self.errors, [])

    def test_mobile_switch_class_and_read_only_board(self):
        other = self.request(self.teacher, "POST", "/classes", status=201, data={"name": "第二课堂" * 12})
        self.request(self.student_client, "POST", "/classes/join", data={"code": other["code"]})
        self.request(self.teacher, "PATCH", "/classes/" + other["id"], data={"archived": True})
        self.request(self.teacher, "POST", self.board, status=201, data={
            "title": "本班话题", "content": "课程项目", "category": "题目答疑"})
        page = self.open("/classes?tab=discussion&room=" + self.room["id"])
        page.set_viewport_size({"width": 320, "height": 660})
        expect(page.locator(".topic")).to_have_count(1)
        page.get_by_role("button", name="切换班级").click()
        page.get_by_role("menuitem", name="第二课堂").click()
        expect(page.locator(".discussions")).to_contain_text("班级已归档")
        expect(page.locator(".topic")).to_have_count(0)
        expect(page.get_by_role("button", name="发布讨论")).to_have_count(0)
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        page = self.open("/classes?room=" + other["id"], teacher=True)
        expect(page.locator(".room-title")).to_contain_text("已归档")
        expect(page.locator(".stacked-table tbody tr")).to_have_count(1)
        for action in ("移除", "导入成员", "安排考试", "班级操作"):
            expect(page.get_by_role("button", name=action, exact=True)).to_have_count(0)
        self.assertEqual(self.errors, [])

    def test_long_class_name_in_practice_picker_fits_and_opens_by_keyboard(self):
        other = self.request(self.teacher, "POST", "/classes", status=201, data={"name": "Z" * 59})
        self.request(self.student_client, "POST", "/classes/join", data={"code": other["code"]})
        self.page.set_viewport_size({"width": 320, "height": 660})
        page = self.open("/workspace/E1002")
        page.get_by_role("button", name="题目", exact=True).click()
        page.get_by_role("button", name="本班讨论 · 选择班级").click()
        option = page.get_by_role("menuitem", name=other["name"])
        expect(option).to_be_visible()
        expect(option).to_be_in_viewport(ratio=1)
        with page.expect_popup() as popup:
            option.press("Enter")
        expect(popup.value.locator(".room-title")).to_contain_text(other["name"])
        expect(popup.value.locator(".focus-row")).to_contain_text("E1002")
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
        expect(page.get_by_role("button", name="参考题解")).to_have_count(0)
        self.open("/grades?exam=" + eid, teacher=True)
        page.get_by_text("同时开放参考题解", exact=True).click()
        expect(page.get_by_label("同时开放参考题解")).to_be_checked()
        page.get_by_role("button", name="发布成绩", exact=True).click()
        page.locator(".el-message-box").get_by_role("button", name="确定").click()
        expect(page.get_by_text("参考题解已开放", exact=True).first).to_be_visible()
        self.request(self.teacher, "POST", self.board, data={"title": "课堂讲解", "category": "考试复盘",
                     "content": "重放事件的设计", "examId": eid, "problemId": "E1002"}, status=201)
        self.open("/reports/" + sid)
        page.get_by_role("button", name="参考题解").click()
        expect(page.locator(".solution")).to_contain_text("幂等")
        page.get_by_role("link", name="本班讨论 · 1").click()
        expect(page.locator(".focus-row")).to_contain_text("课程小测")
        expect(page.locator(".topic")).to_contain_text("课堂讲解")
        page.get_by_role("button", name="发布讨论").click()
        dialog = page.get_by_role("dialog")
        expect(dialog).to_contain_text("课程小测")
        expect(dialog).to_contain_text("E1002")
        expect(dialog.get_by_role("combobox")).to_have_count(0)
        dialog.get_by_placeholder("一句话说清你的问题或想法").fill("回调复盘")
        dialog.locator("textarea").fill("如何校验同一条消息？")
        dialog.get_by_role("button", name="发布", exact=True).click()
        expect(page.locator(".question .links")).to_contain_text("课程小测")
        expect(page.locator(".question .links")).to_contain_text("E1002")
        page.get_by_role("link", name="返回班级讨论").click()
        expect(page.locator(".topic")).to_have_count(2)
        self.assertEqual(self.errors, [])
