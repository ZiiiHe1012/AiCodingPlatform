from datetime import datetime, timedelta, timezone
from threading import Thread
from unittest.mock import patch
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

from backend import evaluation, grading, model_client
from test.support import ApiTestCase


class BrowserTestCase(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.username = "browser_student"
        self.student_client, self.student_id = self.student(self.username)
        server = make_server("127.0.0.1", 0, self.app, threaded=True)
        thread = Thread(target=server.serve_forever)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.origin = f"http://127.0.0.1:{server.server_port}"

        playwright = sync_playwright().start()
        self.addCleanup(playwright.stop)
        browser = playwright.chromium.launch(channel="chrome")
        self.addCleanup(browser.close)
        self.page = browser.new_page(viewport={"width": 1440, "height": 960})

    def login(self):
        self.page.goto(self.origin)
        self.page.get_by_placeholder("输入用户名").fill(self.username)
        self.page.get_by_placeholder("输入密码").fill("test-password")
        self.page.get_by_role("button", name="登录", exact=True).click()


class StudentBrowserTests(BrowserTestCase):
    def test_search_shortcut_and_mobile_navigation(self):
        self.login()
        page = self.page
        expect(page.get_by_role("link", name=self.username)).to_be_visible()
        page.keyboard.press("ControlOrMeta+k")
        search = page.get_by_label("全局搜索题目")
        expect(search).to_be_focused()
        search.fill("E1002")
        search.press("Enter")
        expect(page.locator(".problem-list tbody tr")).to_have_count(1)
        page.set_viewport_size({"width": 390, "height": 844})
        toggle = page.get_by_role("button", name="展开左侧导航")
        toggle.click()
        expect(page.get_by_role("button", name="关闭导航")).to_be_focused()
        page.keyboard.press("Escape")
        expect(toggle).to_be_focused()
        page.get_by_role("button", name="筛选", exact=True).click()
        expect(page.locator("#catalog-filters")).to_be_visible()
        page.get_by_role("button", name="重置筛选").click()
        expect(page.locator(".problem-list tbody tr").nth(1)).to_be_visible()

    def test_brand_and_lazy_profile_controls(self):
        self.page.goto(self.origin + "/login")
        mark = self.page.locator(".account-wordmark img")
        expect(mark).to_be_visible()
        self.page.wait_for_function("document.querySelector('.account-wordmark img')?.naturalWidth > 0")
        mark_url = mark.get_attribute("src")
        self.assertEqual(mark_url, self.page.locator('link[rel="icon"]').get_attribute("href"))
        self.login()
        expect(self.page.locator(".brand img")).to_have_attribute("src", mark_url)
        self.assertEqual(self.page.request.get(self.origin + mark_url).headers["content-type"].split(";")[0], "image/svg+xml")
        self.page.get_by_role("link", name="个人设置", exact=True).click()
        self.page.locator(".profile-settings-form .el-select").click()
        expect(self.page.get_by_role("option", name="Python", exact=True)).to_be_visible()

    def test_workspace_exports_edited_files_offline(self):
        self.login()
        expect(self.page.get_by_role("link", name=self.username)).to_be_visible()
        self.page.goto(self.origin + "/workspace/E1002")
        editor = self.page.get_by_label("项目文件编辑器").locator(".view-lines")
        editor.click()
        self.page.keyboard.press("ControlOrMeta+a")
        self.page.keyboard.insert_text("# unsynced offline edit")
        self.page.context.set_offline(True)
        with self.page.expect_download() as downloaded:
            self.page.get_by_role("button", name="导出项目").click()
        with ZipFile(downloaded.value.path()) as archive:
            self.assertEqual(archive.read("app/payments.py").decode(), "# unsynced offline edit")

    def test_login_and_refresh_problem_catalog(self):
        self.login()
        page = self.page
        page.get_by_role("navigation").get_by_role("link", name="探索题库").click()
        heading = page.get_by_role("heading", name="探索题库", exact=True)
        expect(heading).to_be_visible()
        task = page.get_by_role("table").get_by_role("link").first
        expect(task).to_be_visible()
        title = task.inner_text()

        page.reload()
        expect(page).to_have_url(self.origin + "/problems")
        expect(heading).to_be_visible()
        expect(page.get_by_role("table").get_by_role("link", name=title, exact=True)).to_be_visible()
        expect(page.get_by_role("link", name=self.username)).to_be_visible()

    def test_terminal_and_clicking_a_ticket_in_the_rendered_preview(self):
        self.login()
        page = self.page
        expect(page.get_by_role("link", name=self.username)).to_be_visible()
        page.set_viewport_size({"width": 980, "height": 900})
        page.goto(self.origin + "/workspace/E1001")
        original = self.request(self.student_client, "GET", "/problems/E1001")["files"]["src/tickets.ts"]
        page.get_by_role("button", name="检查项目").click()
        expect(page.locator(".run-output pre")).to_contain_text("退出码 1", timeout=90000)
        fixed = original.replace("  return { ...ticket", "  if (changes.status === 'active' && !ticket.assignee) throw Error('未指派');\n  return { ...ticket")
        fixed += "\nseedTickets.push({ ...seedTickets[0], id: 'T-BROWSER', title: '浏览器测试工单' });"
        editor = page.get_by_label("项目文件编辑器")
        editor.locator(".view-lines").click()
        page.keyboard.press("ControlOrMeta+a")
        page.keyboard.insert_text(fixed)
        page.get_by_role("button", name="保存", exact=True).click()
        expect(page.locator(".editor-status")).to_contain_text("已同步到服务器")
        page.reload()
        saved = self.request(self.student_client, "GET", f"/drafts/{self.student_id}:practice-E1001:E1001")
        self.assertEqual([line.strip() for line in saved["files"]["src/tickets.ts"].splitlines()],
                         [line.strip() for line in fixed.splitlines()])
        expect(editor).to_be_visible()
        with page.expect_popup() as opened:
            page.get_by_role("button", name="个人沙箱").click()
        terminal = opened.value
        dialog = terminal.get_by_role("main", name="个人沙箱")
        expect(dialog.get_by_text("浏览器工作区")).to_be_visible()
        expect(dialog.get_by_text("生成配对码")).to_have_count(0)
        requests = []
        page.on("request", lambda req: requests.append(req.url))
        with patch("backend.sandbox.execute", side_effect=AssertionError("Browser checks must execute on the student device")) as server_docker:
            dialog.get_by_label("终端命令").fill("npm test")
            dialog.get_by_role("button", name="执行命令").click()
            output = dialog.get_by_label("终端输出")
            expect(output).to_contain_text("退出码 0", timeout=90000)
            self.assertNotRegex(output.inner_text(), r"[\x1b\x9b]")
            with terminal.expect_popup() as opened_preview:
                dialog.get_by_role("button", name="构建网页预览").click()
            preview_page = opened_preview.value
            preview = preview_page.frame_locator('iframe[title="当前工程的网页预览"]')
            ticket = preview.get_by_role("button", name="浏览器测试工单", exact=False)
            ticket.click(timeout=45000)
            expect(preview.get_by_role("heading", name="浏览器测试工单")).to_be_visible()
            self.assertEqual(preview_page.locator("iframe").get_attribute("sandbox"), "allow-scripts")
            size = preview_page.locator("iframe").bounding_box()
            self.assertGreater(size["width"], .90 * preview_page.evaluate("innerWidth"))
            self.assertGreater(size["height"], .75 * preview_page.evaluate("innerHeight"))
            self.assertFalse(any("/local-runner/" in url or "/student-runner.py" in url or url.endswith("/preview") for url in requests))
            server_docker.assert_not_called()

    def test_student_edits_checks_and_hands_in_the_saved_project(self):
        admin = self.login_builtin("builtin-admin")
        self.request(admin, "PUT", "/settings/ai", data={"name": "offline", "url": "https://model.invalid"})
        room = self.request(self.teacher, "POST", "/classes", status=201, data={"name": "浏览器测试班"})
        self.request(self.student_client, "POST", "/classes/join", data={"code": room["code"]})
        now = datetime.now(timezone.utc)
        exam = self.request(self.teacher, "POST", "/exams", status=201, data={
            "title": "支付项目考试", "classId": room["id"], "problemIds": ["E1002"], "weights": [100],
            "model": "offline", "start": (now - timedelta(minutes=5)).isoformat(),
            "end": (now + timedelta(hours=1)).isoformat(),
        })
        exam_url = f"/exams/{exam['id']}"
        self.request(self.teacher, "POST", exam_url + "/publish", data={})

        self.login()
        page = self.page
        page.get_by_role("navigation").get_by_role("link", name="考试中心").click()
        page.get_by_role("button", name="查看详情").click()
        page.get_by_text("我已阅读并理解上述考试规则", exact=True).click()
        with page.expect_popup() as work:
            page.get_by_role("button", name="进入考试").click()
        page = work.value

        source = "app/payments.py"
        code = "def browser_total(items): return 0"
        editor = page.get_by_label("项目文件编辑器")
        editor.locator(".view-lines").click()
        page.keyboard.press("ControlOrMeta+a")
        page.keyboard.insert_text(code)
        page.get_by_role("button", name="保存", exact=True).click()
        expect(page.locator(".editor-status")).to_contain_text("已同步到服务器")
        saved = self.request(self.student_client, "GET", exam_url + "/drafts/E1002")
        self.assertEqual(saved["files"][source], code)
        page.reload()
        expect(editor.locator(".view-lines")).to_contain_text("browser_total")

        page.get_by_placeholder("描述你的问题…").fill("请改为汇总输入金额。")
        with page.expect_response(lambda r: r.url.endswith("/ai/messages") and r.request.method == "POST") as posted:
            page.get_by_role("button", name="发送 AI 消息").click()
        self.assertEqual(posted.value.status, 202)
        answer = code.replace("return 0", "return sum(items)")
        model_actions = [
            ({"action": "search", "find": "browser_total"}, 5),
            ({"action": "edit", "file": source, "before": "return 0", "after": "return sum(items)"}, 5),
            ({"action": "test"}, 5),
            ({"action": "finish", "text": "请确认金额汇总的修改。"}, 5),
        ]
        with self.app.app_context(), patch.object(model_client, "chat", side_effect=model_actions) as model:
            self.assertTrue(evaluation.work_once(posted.value.json()["data"]["job_id"]))
        self.assertIn("ImportError", model.call_args.args[0][-1]["content"])
        page.get_by_role("button", name="展开处理记录").click()
        expect(page.get_by_role("list", name="处理记录")).to_contain_text("已搜索项目")
        page.get_by_role("button", name="预览文件建议").click()
        dialog = page.get_by_role("dialog", name="确认应用 AI 建议")
        expect(dialog.locator(".diff-pair pre").first).to_contain_text("return 0")
        expect(dialog.locator(".diff-pair pre").last).to_contain_text("return sum(items)")
        dialog.get_by_role("button", name="应用到 " + source).click()

        with page.expect_response(lambda r: r.url.endswith("/runs") and r.request.method == "POST") as check:
            page.get_by_role("button", name="检查项目").click()
        self.assertEqual(check.value.status, 202)
        output = page.locator(".run-output pre")
        expect(output).to_contain_text("ImportError", timeout=90000)
        expect(output).to_contain_text("app.payments")

        with page.expect_response(lambda r: r.url.endswith("/submissions") and r.request.method == "POST") as submit:
            page.get_by_role("button", name="提交项目").click()
        self.assertEqual(submit.value.status, 202)
        self.assertEqual(submit.value.json()["data"]["kind"], "process")
        page.get_by_role("button", name="交卷", exact=True).click()
        page.get_by_role("button", name="确认交卷", exact=True).click()
        expect(page.locator(".work-notice")).to_contain_text("交卷完成")
        sheet = self.request(self.student_client, "GET", exam_url + "/answer-sheet")
        self.assertEqual(sheet["drafts"]["E1002"]["files"][source], answer)
        self.assertNotEqual(sheet["submissions"]["E1002"], submit.value.json()["data"]["id"])
        expect(page.locator(".work-notice")).to_contain_text(sheet["receipt"])
        expect(page.get_by_role("button", name="交卷", exact=True)).to_be_disabled()

    def test_teacher_sets_strength_and_student_sees_it_in_workspace(self):
        from backend.auth import BUILTIN_ACCOUNTS
        page = self.page
        page.goto(self.origin + "/settings/ai")
        username, password, _, _ = BUILTIN_ACCOUNTS["builtin-teacher"]
        page.get_by_label("用户名").fill(username)
        page.get_by_label("密码", exact=True).fill(password)
        page.get_by_role("button", name="登录", exact=True).click()
        page.get_by_role("radio", name="中档", exact=False).check()
        page.get_by_role("button", name="保存辅助强度").click()
        expect(page.get_by_text("辅助强度已保存。", exact=True)).to_be_visible()
        page.reload()
        expect(page.get_by_role("radio", name="中档", exact=False)).to_be_checked()
        page.context.clear_cookies()
        self.login()
        expect(page.get_by_role("link", name=self.username)).to_be_visible()
        page.goto(self.origin + "/workspace/E1002")
        expect(page.get_by_text("中档 · 详细指导", exact=True)).to_be_visible()
        page.goto(self.origin + "/settings/ai")
        expect(page.get_by_text("此页面仅对教师和管理员开放。", exact=True)).to_be_visible()
        expect(page.get_by_role("button", name="保存辅助强度")).to_have_count(0)

    def test_dashboard_does_not_reuse_an_earlier_score_for_a_pending_attempt(self):
        data = {"problem_version_id": "E1002", "files": {"app/payments.py": "pass"}}
        first = self.request(self.student_client, "POST", "/submissions", status=202,
                             headers={"Idempotency-Key": "graded"}, data=data)
        with self.app.app_context(), patch.object(evaluation, "_grade", return_value=("review", {}, "教师评阅")):
            self.assertTrue(evaluation.work_once())
        admin = self.login_builtin("builtin-admin")
        self.request(admin, "POST", "/submissions/" + first["id"] + "/adjustments",
                     data={"grade_version": 1, "dimensions": [0] * 6, "reason": "未实现支付回调。"})
        self.request(self.student_client, "POST", "/submissions", status=202,
                     headers={"Idempotency-Key": "pending"}, data=data)
        self.login()
        expect(self.page.locator(".personal-project-list a")).to_have_count(1)
        expect(self.page.locator(".personal-project-score")).to_have_count(0)
        expect(self.page.locator(".personal-overview dl div").filter(has_text="最高成绩").locator("dd")).to_have_text("0分")

    def test_report_shows_criterion_scores_and_evidence_sources(self):
        receipt = self.request(self.student_client, "POST", "/submissions", status=202,
                               headers={"Idempotency-Key": "criterion-report"},
                               data={"problem_version_id": "E1002", "files": {
                                   "app/payments.py": "def total(items): return sum(items)",
                                   "tests/test_total.py": "assert total([]) == 0"},
                                   "explanation": "空列表应返回零，实测为零。"})
        implementation = {"file": "app/payments.py", "quote": "return sum(items)"}
        refs = {"D3": implementation, "D4": implementation,
                "D5": {"file": "tests/test_total.py", "quote": "assert total([]) == 0"},
                "D6": {"quote": "空列表应返回零"}}
        rows = [{"id": dim, "suggestion": "补充重复回调场景。",
                 "criteria": {key: {**refs[dim], "line": 1, "score": 50, "reason": rule["partial"]}
                              for key, rule in criteria.items()}}
                for dim, criteria in grading.CRITERIA.items()]
        with (self.app.app_context(), patch.object(model_client, "configured", return_value=True),
              patch.object(model_client, "model_name", return_value="test-grader"),
              patch.object(grading, "sandbox", return_value={"code": 1, "output": ""}),
              patch.object(model_client, "chat", return_value=({"dimensions": rows}, 100))):
            self.assertTrue(evaluation.work_once())
        self.login()
        expect(self.page.get_by_role("link", name=self.username)).to_be_visible()
        self.page.goto(self.origin + "/reports/" + receipt["id"])
        for name, source in [("断言与回归", "tests/test_total.py:1"), ("验证证据", "验证说明:1")]:
            summary = self.page.locator("summary").filter(has_text=name)
            expect(summary).to_contain_text("50 分")
            summary.click()
            expect(self.page.locator("details[open] code").filter(has_text=source)).to_be_visible()

    def test_swe_catalog_submission_and_teacher_review(self):
        from backend.auth import BUILTIN_ACCOUNTS
        room = self.request(self.teacher, "POST", "/classes", status=201, data={"name": "工程研判"})
        self.request(self.student_client, "POST", "/classes/join", data={"code": room["code"]})
        now = datetime.now(timezone.utc)
        exam = self.request(self.teacher, "POST", "/exams", status=201, data={
            "title":"标记收集", "classId":room["id"], "problemIds":["E1013"], "weights":[100],
            "start": (now-timedelta(minutes=2)).isoformat(), "end": (now+timedelta(hours=1)).isoformat()})
        path = "/exams/" + exam["id"]
        self.request(self.teacher, "POST", path + "/publish", data={})

        self.login()
        page = self.page
        page.get_by_role("navigation").get_by_role("link", name="探索题库").click()
        page.get_by_role("button", name="筛选标签 SWE-bench", exact=True).first.click()
        expect(page.get_by_role("row").filter(has_text="E1013")).to_be_visible()
        expect(page.get_by_role("row").filter(has_text="E1014")).to_be_visible()
        expect(page.get_by_role("row").filter(has_text="E1001")).to_have_count(0)

        page.goto(self.origin + path)
        page.get_by_text("我已阅读并理解上述考试规则", exact=True).click()
        with page.expect_popup() as work:
            page.get_by_role("button", name="进入考试").click()
        page = work.value
        page.get_by_text("题目来源", exact=True).click()
        expect(page.get_by_role("link", name="下载完整原仓基线")).to_be_visible()
        expect(page.get_by_role("link", name="上游 PR")).to_have_count(0)
        page.get_by_role("button", name="评分量规").click()
        page.locator("summary").filter(has_text="断言与回归").click()
        expect(page.get_by_text("100 分：断言核对关键结果与副作用，缺陷重现时会失败")).to_be_visible()
        page.get_by_role("button", name="项目任务").click()
        with page.expect_response(lambda r: r.url.endswith("/submissions") and r.request.method == "POST") as denied:
            page.get_by_role("button", name="提交项目").click()
        self.assertEqual(denied.value.status, 422)
        page.get_by_role("button", name="验证说明", exact=True).click()
        answers = {"独立诊断":"左右插件同名但值不同，读取属性时只找到第一个父类。",
                   "方案取舍":"保留每个直接声明并按方法解析顺序合并，不在写入时缓存继承数据。",
                   "验证证据":"新增左右分支相同标记测试，旧结果少一项，修复后返回两项。"}
        for label, value in answers.items():
            page.get_by_role("textbox", name=label, exact=True).fill(value)
        with page.expect_response(lambda r: r.url.endswith("/submissions") and r.request.method == "POST") as accepted:
            page.get_by_role("button", name="提交项目").click()
        self.assertEqual(accepted.value.status, 202)
        page.get_by_role("button", name="交卷", exact=True).click()
        page.get_by_role("button", name="确认交卷", exact=True).click()
        expect(page.locator(".work-notice")).to_contain_text("交卷完成")

        teacher = page.context.browser.new_context()
        self.addCleanup(teacher.close)
        username, password, _, _ = BUILTIN_ACCOUNTS["builtin-teacher"]
        auth = teacher.request.post(self.origin + "/api/v1/auth/login", data={"username":username,"password":password})
        self.assertEqual(auth.status, 200)
        grades = teacher.new_page()
        grades.goto(self.origin + "/grades")
        grades.get_by_role("button", name="人工处理").click()
        expect(grades.get_by_text("学生独立研判与验证证据", exact=True)).to_be_visible()
        for value in answers.values():
            expect(grades.locator("dialog pre, .el-dialog pre").first).to_contain_text(value)
