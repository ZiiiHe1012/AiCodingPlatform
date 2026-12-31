from datetime import datetime, timedelta, timezone

from unittest.mock import patch

from playwright.sync_api import expect

from backend import evaluation
from backend.auth import BUILTIN_ACCOUNTS
from test.browser_flow import BrowserTestCase


class ClassroomBrowserTests(BrowserTestCase):
    def setUp(self):
        super().setUp()
        self.room = self.request(self.teacher, "POST", "/classes", data={"name": "工程实践班"}, status=201)

    def test_invited_registration_and_lightweight_catalog(self):
        self.app.config["INVITE_ONLY"] = True
        page = self.page
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(self.origin + "/login?mode=register")
        expect(page.get_by_placeholder("班级邀请码")).to_be_visible()
        page.get_by_placeholder("输入用户名").fill("new_student")
        page.get_by_placeholder("希望大家如何称呼你").fill("新同学")
        page.get_by_placeholder("输入密码", exact=True).fill("test-password")
        page.get_by_placeholder("再次输入密码").fill("test-password")
        page.get_by_placeholder("班级邀请码").fill(self.room["code"].lower())
        with page.expect_response(lambda r: "/problems?" in r.url) as catalog:
            page.get_by_role("button", name="创建并进入", exact=True).click()
        self.assertNotIn("files", catalog.value.json()["data"]["items"][0])
        expect(page.get_by_role("heading", name="新同学")).to_be_visible()
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
        self.assertIsNone(page.evaluate("localStorage.getItem('codelab-demo-v1')"))
        rooms = page.request.get(self.origin + "/api/v1/classes").json()["data"]
        self.assertEqual([room["id"] for room in rooms], [self.room["id"]])

    def test_offline_work_survives_reload_and_resyncs(self):
        page = self.page
        self.login()
        admin = self.login_builtin("builtin-admin")
        self.request(admin, "PUT", "/settings/ai",
                     data={"name": "paused", "url": "https://model.invalid", "daily_call_limit": 0})
        expect(page.get_by_role("link", name=self.username)).to_be_visible()
        page.goto(self.origin + "/workspace/E1002")
        expect(page.get_by_placeholder("AI 暂不可用")).to_be_disabled()
        expect(page.get_by_role("button", name="发送 AI 消息")).to_be_disabled()
        expect(page.locator(".editor-status")).to_contain_text("已同步到服务器")
        page.get_by_role("button", name="验证说明", exact=True).click()
        page.context.set_offline(True)
        page.locator(".explanation-editor textarea").first.fill("断网后补写的验证步骤", timeout=5000)
        expect(page.locator(".editor-status")).to_contain_text("本地")
        page.route("**/api/v1/drafts/**", lambda route: route.abort() if route.request.method == "PUT" else route.continue_())
        page.context.set_offline(False)
        page.wait_for_timeout(250)
        page.unroute("**/api/v1/drafts/**")
        page.on("dialog", lambda dialog: dialog.accept())
        page.reload()
        page.get_by_role("button", name="验证说明", exact=True).click()
        expect(page.locator(".explanation-editor textarea").first).to_have_value("断网后补写的验证步骤")
        expect(page.locator(".editor-status")).to_contain_text("已同步到服务器")
        key = f"{self.student_id}:practice-E1002:E1002"
        saved = self.request(self.student_client, "GET", "/drafts/" + key)
        self.assertEqual(saved["explanation"], "断网后补写的验证步骤")

    def test_clock_skew_hand_in_summary_and_teacher_progress(self):
        self.request(self.student_client, "POST", "/classes/join", data={"code": self.room["code"]})
        now = datetime.now(timezone.utc)
        exam = self.request(self.teacher, "POST", "/exams", status=201, data={
            "title": "课堂测验", "classId": self.room["id"], "problemIds": ["E1002", "E1001"],
            "weights": [50, 50], "start": (now - timedelta(minutes=2)).isoformat(),
            "end": (now + timedelta(minutes=30)).isoformat(),
        })
        path = "/exams/" + exam["id"]
        self.request(self.teacher, "POST", path + "/publish", data={})
        self.login()
        page = self.page
        expect(page.get_by_role("link", name=self.username)).to_be_visible()
        page.set_viewport_size({"width": 390, "height": 844})
        page.add_init_script("const realNow = Date.now; Date.now = () => realNow() + 86400000")
        page.goto(self.origin + path)
        expect(page.get_by_role("timer")).to_contain_text("剩余 00:29:")
        page.get_by_text("我已阅读并理解上述考试规则", exact=True).click()
        page.evaluate("window.open = () => null")
        page.get_by_role("button", name="进入考试").click()
        questions = page.get_by_role("list", name="考试题目")
        expect(questions.get_by_role("button")).to_have_count(2)
        expect(page.locator(".paper-progress")).to_contain_text("0 / 2")
        expect(page.get_by_label("项目文件编辑器")).to_have_count(0)
        expect(page.get_by_role("timer")).to_contain_text("00:29:")
        questions.get_by_role("button", name="订单回调").click()
        expect(page.locator(".editor-status")).to_contain_text("已同步到服务器")
        expect(page.get_by_role("timer")).to_be_in_viewport(ratio=1)
        expect(page.locator(".exam-controls").get_by_role("button", name="交卷")).to_be_in_viewport(ratio=1)
        expect(page.locator(".project-actions").get_by_role("button", name="提交项目")).to_be_in_viewport(ratio=1)
        self.assertLess(page.locator(".work-toolbar").bounding_box()["height"], 100)
        page.get_by_role("button", name="交卷", exact=True).click()
        expect(page.get_by_text("已作答 0 / 2", exact=False)).to_be_visible()
        page.get_by_role("button", name="继续作答").click()
        page.get_by_role("button", name="验证说明", exact=True).click()
        page.locator(".explanation-editor textarea").first.fill("核对支付记录")
        picker = page.get_by_role("navigation", name="考试题目")
        previous = picker.get_by_role("button", name="上一题")
        following = picker.get_by_role("button", name="下一题")
        expect(picker).to_be_in_viewport(ratio=1)
        expect(picker).to_contain_text("1/2")
        expect(previous).to_be_disabled()
        following.click()
        expect(picker).to_contain_text("2/2")
        expect(following).to_be_disabled()
        expect(page.locator(".editor-status")).to_contain_text("已同步到服务器")
        page.get_by_role("button", name="返回试卷总览").click()
        expect(page.locator(".paper-progress")).to_contain_text("1 / 2")
        expect(questions.get_by_role("button", name="工单协作台")).to_contain_text("未作答")
        first = questions.get_by_role("button", name="订单回调")
        expect(first).to_contain_text("50 分")
        expect(first).to_contain_text("已作答")
        first.click()
        expect(picker).to_contain_text("1/2")
        page.get_by_role("button", name="验证说明", exact=True).click()
        expect(page.locator(".explanation-editor textarea").first).to_have_value("核对支付记录")
        page.get_by_role("button", name="返回试卷总览").click()
        page.locator(".overview-bar").get_by_role("button", name="交卷", exact=True).click()
        expect(page.get_by_text("已作答 1 / 2，第 2 题未作答。交卷后无法继续修改。", exact=True)).to_be_visible()
        page.get_by_role("button", name="确认交卷", exact=True).click()
        expect(page.locator(".receipt")).to_contain_text("交卷回执")
        expect(page.get_by_text("已交卷 · 等待成绩公布")).to_be_visible()
        expect(page.locator(".paper-total")).to_have_count(0)
        username, password = BUILTIN_ACCOUNTS["builtin-teacher"][:2]
        login = page.request.post(self.origin + "/api/v1/auth/login", data={"username": username, "password": password})
        self.assertTrue(login.ok)
        page.goto(self.origin)
        expect(page.get_by_role("heading", name="教学工作台")).to_be_visible()
        page.goto(self.origin + path)
        expect(page.get_by_role("row").filter(has_text=self.username)).to_contain_text("已交卷")
        expect(page.locator(".roster tbody tr").first).to_be_in_viewport(ratio=1)
        expect(page.locator(".paper-list")).to_be_hidden()
        page.get_by_role("button", name="考试规则与题目").click()
        expect(page.locator(".paper-list .question")).to_have_count(2)
        expect(page.get_by_role("button", name="进入考试")).to_have_count(0)

    def test_released_exam_opens_its_final_instead_of_a_newer_practice(self):
        student = self.student_client
        self.request(student, "POST", "/classes/join", data={"code": self.room["code"]})
        now = datetime.now(timezone.utc)
        deadline = (now + timedelta(hours=1)).isoformat(timespec="milliseconds")
        paper = self.request(self.teacher, "POST", "/exams", status=201, data={
            "title": "期末考试", "classId": self.room["id"], "problemIds": ["E1002", "E1001"], "weights": [40, 60],
            "start": (now - timedelta(minutes=2)).isoformat(), "end": deadline,
        })
        root = "/exams/" + paper["id"]
        self.request(self.teacher, "POST", root + "/publish", data={})
        lease = self.request(student, "POST", root + "/sessions", data={"client_id": "report-test"})
        headers = {"X-Exam-Session": lease["session_id"]}
        self.request(student, "PUT", f"/drafts/{self.student_id}:{paper['id']}:E1002", headers=headers,
                     data={"version": 0, "activeFile": "app/payments.py", "files": {"app/payments.py": "pass"}})
        sheet = self.request(student, "POST", root + "/answer-sheet", headers=headers, status=201)
        sid = sheet["submissions"]["E1002"]
        with self.app.app_context(), patch.object(evaluation, "_grade", return_value=("review", {}, "待复核")):
            self.assertTrue(evaluation.work_once())
        self.request(self.teacher, "POST", f"/submissions/{sid}/adjustments",
                     data={"reason": "评分完成", "grade_version": 1, "dimensions": [81] * 6})
        with patch("backend.assessments.now", return_value=deadline):
            self.request(self.teacher, "POST", root + "/grades/publish", data={})
        self.request(student, "POST", "/submissions", status=202, headers={"Idempotency-Key": "newer"},
                     data={"problem_version_id": "E1001", "files": {"src/tickets.ts": "export {}"}})
        self.login()
        page = self.page
        expect(page.locator(".personal-home")).to_be_visible()
        for path in ("/exams", root):
            page.goto(self.origin + path)
            page.get_by_role("button", name="查看成绩").click()
            expect(page.locator(".paper-total")).to_contain_text("32.40")
            expect(page.get_by_role("button", name="订单回调")).to_contain_text("32.40 / 40 分")
            expect(page.get_by_role("button", name="工单协作台")).to_contain_text("未作答")
            expect(page.get_by_role("button", name="工单协作台")).to_contain_text("0 / 60 分")
            if path == root:
                page.get_by_role("button", name="订单回调").click()
                expect(page.locator(".work-notice")).to_contain_text(sheet["receipt"])
                expect(page.get_by_role("timer")).to_have_count(0)
                page.get_by_role("button", name="返回试卷总览").click()
            page.get_by_role("link", name="查看报告").click()
            expect(page.locator(".report-overview")).to_contain_text(sid)
            expect(page.locator(".report-overview")).to_contain_text("81.00")
            expect(page.locator(".history-row.active")).to_contain_text("答卷")
            if path == "/exams":
                page.get_by_role("link", name="返回试卷总览").click()
                expect(page.locator(".paper-total")).to_contain_text("32.40")
        page.locator(".history-row").filter(has_text="练习").first.click()
        expect(page.locator(".report-overview")).not_to_contain_text(sid)
        page.set_viewport_size({"width": 390, "height": 844})
        expect(page.locator(".history-list")).to_be_hidden()
        page.locator(".history-picker").click()
        page.get_by_role("option", name="答卷").click()
        expect(page.locator(".report-overview")).to_contain_text(sid)
        expect(page.locator(".report-score").first).to_be_in_viewport(ratio=1)

    def test_adding_and_removing_questions_keeps_manual_weights(self):
        page = self.page
        username, password = BUILTIN_ACCOUNTS["builtin-teacher"][:2]
        self.assertTrue(page.request.post(self.origin + "/api/v1/auth/login",
                                         data={"username": username, "password": password}).ok)
        page.goto(self.origin + "/exams/new")
        page.get_by_role("button", name="下一步").click()
        title = page.get_by_placeholder("例如：AI Coding · 项目迭代测评")
        expect(title).to_be_focused()
        title.fill("权重")
        page.get_by_role("button", name="下一步").click()
        choices = page.locator(".selection-table .el-checkbox")
        fields = page.locator(".selected-list").get_by_role("spinbutton")
        choices.nth(0).click()
        choices.nth(1).click()
        for i, value in enumerate(("70", "30")):
            expect(fields.nth(i)).to_have_value("50")
            fields.nth(i).fill(value)
            fields.nth(i).press("Tab")
        choices.nth(2).click()
        expect(fields.first).to_have_value("70")
        expect(page.get_by_text("超出 1%", exact=False)).to_be_visible()
        page.get_by_role("button", name="下一步").click()
        expect(choices.first).to_be_visible()
        choices.nth(2).click()
        expect(fields.first).to_have_value("70")
        expect(fields.last).to_have_value("30")
        page.locator(".builder-body .filter-row .el-select").nth(2).click()
        page.get_by_role("option", name="需求实现", exact=True).click()
        expect(page.locator(".selection-table")).not_to_contain_text("订单回调")
        expect(page.locator(".selected-list")).to_contain_text("订单回调")
        page.set_viewport_size({"width": 390, "height": 844})
        expect(page.locator(".selected-list")).to_be_hidden()
        page.get_by_role("button", name="已选择 2 道题目").click()
        expect(fields.first).to_be_in_viewport(ratio=1)
        expect(fields.last).to_have_value("30")
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))
        page.get_by_role("button", name="下一步").click()
        expect(page.locator(".publish-problem").first).to_contain_text("70%")

    def test_teacher_reopens_edits_and_publishes_a_draft(self):
        self.request(self.student_client, "POST", "/classes/join", data={"code": self.room["code"]})
        page = self.page
        page.set_default_timeout(10000)
        username, password = BUILTIN_ACCOUNTS["builtin-teacher"][:2]
        self.assertTrue(page.request.post(self.origin + "/api/v1/auth/login",
                                         data={"username": username, "password": password}).ok)
        page.goto(self.origin)
        page.get_by_role("button", name="创建班级考试").click()
        page.get_by_placeholder("例如：AI Coding · 项目迭代测评").fill("工程测试")
        page.get_by_text("发布后立即开始", exact=True).click()
        page.get_by_role("spinbutton", name="考试时长（分钟）").fill("5")
        page.get_by_role("button", name="下一步").click()
        page.locator(".selection-table .el-checkbox").first.click()
        page.get_by_role("button", name="下一步").click()
        page.get_by_role("button", name="保存草稿").click()
        expect(page.get_by_text("发布后立即开始", exact=False)).to_be_visible()
        expect(page.get_by_text("1 道题 · 5 分钟", exact=False)).to_be_visible()
        page.get_by_role("button", name="编辑草稿").click()
        title = page.get_by_placeholder("例如：AI Coding · 项目迭代测评")
        expect(title).to_have_value("工程测试")
        expect(page.get_by_text("发布后立即开始", exact=True)).to_be_visible()
        expect(page.get_by_role("spinbutton", name="考试时长（分钟）")).to_have_value("5")
        title.fill("工程测验 · 修订")
        page.get_by_role("button", name="下一步").click()
        extra = page.locator(".selection-table .el-checkbox").nth(1)
        extra.click()
        expect(page.locator(".selected-list").get_by_role("spinbutton").first).to_have_value("100")
        extra.click()
        page.get_by_role("button", name="下一步").click()
        page.get_by_role("button", name="确认发布考试").click()
        expect(page.get_by_role("heading", name="工程测验 · 修订")).to_be_visible()
        expect(page.get_by_role("row").filter(has_text=self.username)).to_contain_text("未进入")
        page.get_by_role("button", name="查看成绩").click()
        expect(page.get_by_role("button", name="发布成绩", exact=True)).to_be_disabled()
        expect(page.get_by_role("row").filter(has_text=self.username)).to_contain_text("未交卷")
        page.get_by_role("button", name="查看与复核").click()
        page.get_by_role("dialog").get_by_role("button", name="关闭", exact=True).last.click()
        page.get_by_role("navigation").get_by_role("link", name="考试中心").click()
        page.get_by_role("button", name="进行中", exact=True).click()
        page.get_by_role("link", name="工程测验 · 修订").click()
        page.locator(".heading-content").get_by_role("link", name="考试中心").click()
        expect(page.get_by_role("button", name="进行中", exact=True)).to_have_attribute("aria-pressed", "true")
        page.get_by_role("navigation").get_by_role("link", name="成绩与复核").click()
        expect(page.locator(".grade-table tr[aria-current]")).to_contain_text(self.username)
        expect(page.get_by_role("dialog")).to_have_count(0)
        paper, = self.request(self.student_client, "GET", "/exams")
        self.assertEqual(paper["title"], "工程测验 · 修订")
        self.assertEqual(paper["status"], "进行中")

    def test_saving_after_a_conflict_retains_both_versions(self):
        page = self.page
        self.login()
        expect(page.get_by_role("link", name=self.username)).to_be_visible()
        page.goto(self.origin + "/workspace/E1002")
        expect(page.locator(".editor-status")).to_contain_text("已同步到服务器")
        path = f"/drafts/{self.student_id}:practice-E1002:E1002"
        draft = self.request(self.student_client, "GET", path)
        remote = self.request(self.student_client, "PUT", path, data={**draft, "explanation": "平板上的修改"})
        page.get_by_role("button", name="验证说明", exact=True).click()
        page.locator(".explanation-editor textarea").fill("电脑上的修改")
        page.keyboard.press("ControlOrMeta+s")
        expect(page.locator(".work-notice")).to_contain_text("草稿版本冲突")
        self.assertEqual(self.request(self.student_client, "GET", path), remote)
        page.get_by_role("button", name="保留我的修改").click()
        page.get_by_role("button", name="保存为新版本").click()
        expect(page.locator(".editor-status")).to_contain_text("已同步到服务器")
        self.assertEqual(self.request(self.student_client, "GET", path)["explanation"], "电脑上的修改")
        versions = self.request(self.student_client, "GET", path + "/versions")
        self.assertEqual([v["version"] for v in versions[:3]], [3, 2, 1])
