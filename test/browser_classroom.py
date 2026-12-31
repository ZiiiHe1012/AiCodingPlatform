from datetime import datetime, timedelta, timezone

from playwright.sync_api import expect

from backend.auth import BUILTIN_ACCOUNTS
from test.browser_flow import BrowserTestCase


class ClassroomBrowserTests(BrowserTestCase):
    def setUp(self):
        super().setUp()
        self.room = self.request(self.teacher, "POST", "/classes", data={"name": "工程实践班"}, status=201)

    def test_exam_session_renewal_failure_and_recovery_are_visible(self):
        self.request(self.student_client, "POST", "/classes/join", data={"code": self.room["code"]})
        now = datetime.now(timezone.utc)
        exam = self.request(self.teacher, "POST", "/exams", status=201, data={
            "title": "会话恢复", "classId": self.room["id"], "problemIds": ["E1002"],
            "weights": [100], "start": (now - timedelta(minutes=2)).isoformat(),
            "end": (now + timedelta(minutes=30)).isoformat(),
        })
        self.request(self.teacher, "POST", "/exams/" + exam["id"] + "/publish", data={})
        self.login()
        page = self.page
        expect(page.get_by_role("link", name=self.username)).to_be_visible()
        page.add_init_script("""(() => {
          const interval = window.setInterval;
          window.setInterval = (callback, delay, ...args) => interval(callback, delay === 30000 ? 1000 : delay, ...args);
        })()""")
        page.goto(self.origin + "/workspace/E1002?exam=" + exam["id"])
        expect(page.locator(".editor-status")).to_contain_text("已同步到服务器")
        pattern = "**/api/v1/exams/*/sessions"
        page.route(pattern, lambda route: route.abort() if route.request.method == "POST" else route.continue_())
        expect(page.get_by_role("status").filter(has_text="考试会话续期失败")).to_be_visible(timeout=10000)
        page.unroute(pattern)
        expect(page.get_by_role("status").filter(has_text="考试会话续期失败")).to_have_count(0, timeout=10000)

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
        page.add_init_script("const realNow = Date.now; Date.now = () => realNow() + 86400000")
        page.goto(self.origin + "/workspace/E1002?exam=" + exam["id"])
        expect(page.locator(".editor-status")).to_contain_text("已同步到服务器")
        page.get_by_role("button", name="交卷", exact=True).click()
        expect(page.get_by_text("已作答 0 / 2", exact=False)).to_be_visible()
        page.get_by_role("button", name="继续作答").click()
        page.get_by_role("button", name="验证说明", exact=True).click()
        page.locator(".explanation-editor textarea").first.fill("核对支付记录")
        picker = page.locator(".work-toolbar .el-select")
        expect(picker).to_contain_text("第 1 题")
        self.assertGreater(picker.locator(".el-select__wrapper").bounding_box()["width"], 100)
        picker.click()
        page.get_by_role("option", name="第 2 题 · E1001").click()
        expect(picker).to_contain_text("第 2 题")
        expect(page.locator(".editor-status")).to_contain_text("已同步到服务器")
        picker.click()
        page.get_by_role("option", name="第 1 题 · E1002").click()
        expect(picker).to_contain_text("第 1 题")
        page.get_by_role("button", name="验证说明", exact=True).click()
        expect(page.locator(".explanation-editor textarea").first).to_have_value("核对支付记录")
        page.get_by_role("button", name="交卷", exact=True).click()
        expect(page.get_by_text("已作答 1 / 2", exact=False)).to_be_visible()
        page.get_by_role("button", name="确认交卷", exact=True).click()
        expect(page.locator(".work-notice")).to_contain_text("交卷完成")
        username, password = BUILTIN_ACCOUNTS["builtin-teacher"][:2]
        login = page.request.post(self.origin + "/api/v1/auth/login", data={"username": username, "password": password})
        self.assertTrue(login.ok)
        page.goto(self.origin)
        expect(page.get_by_role("heading", name="教学工作台")).to_be_visible()
        page.goto(self.origin + path)
        expect(page.get_by_role("row").filter(has_text=self.username)).to_contain_text("已交卷")
        expect(page.get_by_role("button", name="进入考试")).to_have_count(0)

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
        page.get_by_role("button", name="下一步").click()
        page.get_by_role("button", name="确认发布考试").click()
        expect(page.get_by_role("heading", name="工程测验 · 修订")).to_be_visible()
        expect(page.get_by_role("row").filter(has_text=self.username)).to_contain_text("未进入")
        page.get_by_role("button", name="查看成绩").click()
        expect(page.get_by_role("button", name="发布成绩", exact=True)).to_be_disabled()
        expect(page.get_by_role("row").filter(has_text=self.username)).to_contain_text("未交卷")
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
