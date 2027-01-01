from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Thread
from unittest.mock import patch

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
    def test_opening_local_html_recovers_to_the_served_login(self):
        page = self.page
        root = Path(__file__).resolve().parents[1]
        local = "http://127.0.0.1:4173"
        page.route(local + "/**", lambda route: route.fulfill(
            status=302, headers={"Location": route.request.url.replace(local, self.origin, 1)}))
        page.route(local + "/api/v1/health", lambda route: route.abort(), times=1)
        page.goto((root / "source/index.html").as_uri())
        expect(page.locator("#local-start")).to_contain_text("python -m flask --app app serve")
        expect(page.get_by_role("link", name="打开 CodeLab")).to_have_attribute("href", local + "/")
        expect(page.locator(".startup img")).to_be_hidden()
        for folder in ("source", "dist"):
            with self.subTest(folder=folder):
                page.goto((root / folder / "index.html").as_uri(), wait_until="commit")
                expect(page.get_by_placeholder("输入用户名")).to_be_visible()
                expect(page.locator(".startup")).to_have_count(0)

    def test_illustration_plays_without_extra_controls(self):
        page = self.page
        page.emulate_media(reduced_motion="no-preference")
        page.goto(self.origin + "/login")
        scene = page.locator(".code-scene")
        expect(scene.locator(".chip").first).not_to_have_css("animation-name", "none")
        expect(scene.locator(".chip").first).to_have_css("animation-play-state", "running")
        expect(scene.locator("button")).to_have_count(0)
        self.login()
        expect(page.locator(".personal-home")).to_be_visible()
        expect(scene.locator(".chip").first).not_to_have_css("animation-name", "none")
        expect(scene.locator("button")).to_have_count(0)
        page.emulate_media(reduced_motion="reduce")
        expect(scene.locator(".chip").first).to_have_css("animation-name", "none")

    def test_login_and_refresh_problem_catalog(self):
        self.login()
        page = self.page
        page.get_by_role("navigation").get_by_role("link", name="探索题库").click()
        page.set_viewport_size({"width": 1440, "height": 860})
        heading = page.get_by_role("heading", name="探索题库", exact=True)
        expect(heading).to_be_visible()
        task = page.get_by_role("table").get_by_role("link").first
        expect(task).to_be_visible()
        title = task.inner_text()
        expect(page.locator(".problem-list tbody tr").nth(6)).to_be_in_viewport(ratio=1)
        sheet = page.locator(".heading-art .file-sheet").first
        page.emulate_media(reduced_motion="no-preference")
        expect(sheet).not_to_have_css("animation-name", "none")
        page.emulate_media(reduced_motion="reduce")
        expect(sheet).to_have_css("animation-name", "none")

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
        expect(page.locator(".run-state")).to_contain_text("检查未通过")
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
        page.get_by_role("button", name="进入考试").click()
        page.get_by_text("我已阅读并理解上述考试规则", exact=True).click()
        with page.expect_popup() as work:
            page.get_by_role("button", name="进入考试").click()
        page = work.value

        page.get_by_role("button", name="订单回调").click()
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

        mark = page.locator(".ai-header .assistant-mark")
        expect(mark).to_have_attribute("data-state", "idle")
        expect(editor.locator(".monaco-editor-background").first).to_have_css("background-color", "rgb(252, 253, 255)")
        page.get_by_placeholder("描述你的问题…").fill("请改为汇总输入金额。")
        with page.expect_response(lambda r: r.url.endswith("/ai/messages") and r.request.method == "POST") as posted:
            page.get_by_role("button", name="发送 AI 消息").click()
        self.assertEqual(posted.value.status, 202)
        expect(mark).to_have_attribute("data-state", "queued")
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
        expect(mark).to_have_attribute("data-state", "done")
        page.get_by_role("button", name="展开处理记录").click()
        expect(page.get_by_role("list", name="处理记录")).to_contain_text("已搜索项目")
        page.get_by_role("button", name="预览文件建议").click()
        dialog = page.get_by_role("dialog", name="确认应用 AI 建议")
        expect(dialog.locator(".diff-pair .changed")).to_have_count(2)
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
        expect(page.get_by_role("button", name="交卷", exact=True)).to_have_count(0)
        expect(page.get_by_role("timer")).to_have_count(0)

    def test_assistant_mark_follows_the_last_step_and_stops_after_failure(self):
        self.request(self.login_builtin("builtin-admin"), "PUT", "/settings/ai",
                     data={"name": "offline", "url": "https://model.invalid"})
        self.login()
        page = self.page
        expect(page.locator(".personal-home")).to_be_visible()
        page.goto(self.origin + "/workspace/E1002")
        page.emulate_media(reduced_motion="no-preference")
        task = {"id": "preview", "status": "running", "events": []}
        page.route("**/ai/messages", lambda route: route.fulfill(status=202, json={"data": {"id": task["id"]}}))
        page.route("**/jobs/preview", lambda route: route.fulfill(json={"data": task}))
        page.get_by_placeholder("描述你的问题…").fill("检查当前文件")
        page.get_by_role("button", name="发送 AI 消息").click()
        mark = page.locator(".ai-header .assistant-mark")
        expect(mark).to_have_attribute("data-state", "running")
        for event, step in [("读取文件", "read"), ("搜索项目", "searched"), ("修改工作副本", "edited")]:
            task["events"].append({"event": event, "detail": "app/payments.py"})
            expect(mark).to_have_attribute("data-step", step)
        task.update(status="failed", error="服务暂不可用")
        expect(mark).to_have_attribute("data-state", "failed")
        expect(page.locator(".activity-summary")).to_have_text("请求失败")
        self.assertEqual(mark.evaluate("el => el.getAnimations({subtree: true}).length"), 0)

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
        expect(self.page.locator(".personal-project-list a")).to_be_in_viewport(ratio=1)
        self.assertLess(self.page.locator(".personal-recent").bounding_box()["y"],
                        self.page.locator(".contribution-panel").bounding_box()["y"])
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
        full = self.origin + "/api/v1/submissions/" + receipt["id"]
        reads = []
        self.page.on("request", lambda r: reads.append(r.url) if r.url == full else None)
        self.page.goto(self.origin + "/reports/" + receipt["id"])
        dimension = self.page.locator(".dimension-item").nth(2)
        dimension.focus()
        expect(self.page.locator(".radar circle").nth(2)).to_have_attribute("r", "6")
        for name, source in [("断言与回归", "tests/test_total.py:1"), ("验证证据", "验证说明:1")]:
            summary = self.page.locator("summary").filter(has_text=name)
            expect(summary).to_contain_text("50 分")
            summary.click()
            expect(self.page.locator("details[open] code").filter(has_text=source)).to_be_visible()

        self.assertEqual(reads, [])
        with self.page.expect_download() as download:
            self.page.get_by_role("button", name="项目快照").click()
        self.assertEqual(reads, [full])
        self.assertTrue(download.value.suggested_filename.endswith(".zip"))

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
        question = page.get_by_role("list", name="考试题目").get_by_role("button")
        question.click()
        expect(page.get_by_role("navigation", name="考试题目")).to_have_count(0)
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
        page.get_by_role("textbox", name="独立诊断", exact=True).fill(answers["独立诊断"])
        page.get_by_role("button", name="返回试卷总览").click()
        expect(question).to_contain_text("待补说明")
        page.get_by_role("button", name="交卷", exact=True).click()
        expect(page.get_by_text("请补全验证说明")).to_be_visible()
        page.get_by_role("button", name="继续作答", exact=True).click()
        question.click()
        page.get_by_role("button", name="验证说明", exact=True).click()
        expect(page.get_by_role("textbox", name="独立诊断", exact=True)).to_have_value(answers["独立诊断"])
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


class PhoneLayoutTests(BrowserTestCase):
    def setUp(self):
        super().setUp()
        self.page.set_viewport_size({"width": 390, "height": 844})

    def assert_fits(self):
        self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"))

    def test_workspace_switches_views_without_losing_work(self):
        page = self.page
        self.login()
        expect(page.locator(".personal-home")).to_be_visible()
        page.goto(self.origin + "/workspace/E1001")
        editor = page.get_by_label("项目文件编辑器")
        expect(editor).to_be_in_viewport(ratio=1)
        self.assertGreater(editor.bounding_box()["height"], 540)
        expect(page.locator(".empty-console")).to_be_hidden()
        page.get_by_role("button", name="验证说明", exact=True).click()
        evidence = page.locator(".explanation-editor textarea").first
        evidence.fill("保留验证步骤")
        page.get_by_role("button", name="收起底部面板").click()
        expect(evidence).to_be_hidden()
        page.get_by_role("button", name="展开底部面板").click()
        expect(evidence).to_have_value("保留验证步骤")
        page.get_by_role("button", name="收起底部面板").click()
        editor.locator(".view-lines").click()
        page.keyboard.press("ControlOrMeta+a")
        page.keyboard.insert_text("const example = 1")
        tab = page.get_by_role("tab", name="tickets.ts")
        expect(tab).to_have_attribute("title", "src/tickets.ts · 未保存")
        page.get_by_role("button", name="保存", exact=True).click()
        expect(tab).to_have_attribute("title", "src/tickets.ts · 已修改")
        page.get_by_role("button", name="切换文件资源管理器").click()
        tree = page.get_by_label("项目文件资源管理器")
        tree.get_by_text("README.md", exact=True).click()
        expect(tree).to_be_hidden()
        tab.click()
        page.get_by_role("button", name="题目", exact=True).click()
        statement = page.locator(".work-statement")
        statement.evaluate("el => el.scrollTop = 160")
        page.get_by_role("button", name="验收标准").click()
        page.get_by_role("button", name="项目任务").click()
        self.assertEqual(statement.evaluate("el => el.scrollTop"), 160)
        page.get_by_role("button", name="AI", exact=True).click()
        expect(page.get_by_label("向 AI 助手提问")).to_be_in_viewport(ratio=1)
        page.get_by_role("button", name="代码", exact=True).click()
        expect(editor).to_contain_text("example")
        self.assertEqual(statement.evaluate("el => el.scrollTop"), 160)
        self.assert_fits()

    def test_catalog_remembers_page_scroll_and_filters(self):
        page = self.page
        self.login()
        expect(page.locator(".personal-home")).to_be_visible()
        page.goto(self.origin + "/problems")
        self.assertFalse(page.evaluate("performance.getEntriesByType('resource').some(r => /monaco-base|CodeEditor-/.test(r.name))"))
        page.locator(".el-pager li").get_by_text("2", exact=True).click()
        first = page.get_by_role("table").get_by_role("link").first.inner_text()
        page.evaluate("scrollTo(0, 420)")
        page.reload()
        expect(page.get_by_role("table").get_by_role("link").first).to_have_text(first)
        page.wait_for_function("Math.abs(scrollY - 420) < 2", timeout=3000)
        page.get_by_role("button", name="xarray").click()
        page.get_by_role("button", name="管理我的题库").click()
        expect(page.get_by_role("heading", name="题库管理")).to_be_visible()
        page.go_back()
        expect(page.locator(".repo-shortcuts").get_by_role("button", name="xarray")).to_have_attribute("aria-pressed", "true")
        page.reload()
        expect(page.get_by_role("table").get_by_role("link")).to_have_count(1)
        page.get_by_role("button", name="筛选", exact=True).click()
        page.get_by_role("button", name="重置筛选").click()
        expect(page.get_by_role("table").get_by_role("link")).to_have_count(20)

    def test_catalog_filters_and_problem_editor_tabs(self):
        page = self.page
        self.login()
        expect(page.locator(".personal-home")).to_be_visible()
        page.goto(self.origin + "/problems")
        expect(page.locator(".problem-list tbody tr").nth(3)).to_be_in_viewport(ratio=1)
        expect(page.get_by_role("button", name="重置筛选")).to_be_hidden()
        first = page.locator(".problem-list tbody tr").first
        expect(first.get_by_text("需求实现", exact=True)).to_have_count(1)
        type_filter = first.get_by_role("button", name="筛选标签 需求实现")
        type_filter.click()
        expect(type_filter).to_have_attribute("aria-pressed", "true")
        page.get_by_role("button", name="取消筛选 需求实现").click()
        expect(type_filter).to_have_attribute("aria-pressed", "false")
        repo = page.locator(".repo-shortcuts").get_by_role("button", name="xarray")
        repo.click()
        expect(repo).to_have_attribute("aria-pressed", "true")
        expect(page.get_by_role("table").get_by_role("link")).to_have_count(1)
        self.assert_fits()
        page.get_by_role("button", name="筛选", exact=True).click()
        expect(page.get_by_role("combobox", name="题目难度")).to_be_visible()
        page.get_by_role("button", name="重置筛选").click()
        expect(repo).to_have_attribute("aria-pressed", "false")
        page.get_by_role("button", name="管理我的题库").click()
        page.get_by_role("button", name="新建工程任务").click()
        for tab in ("任务与需求", "项目仓库", "验收与评分", "环境与发布"):
            with self.subTest(tab=tab):
                button = page.get_by_role("button", name=tab, exact=True)
                expect(button).to_be_in_viewport(ratio=1)
                button.click()
                expect(button).to_have_attribute("aria-pressed", "true")
                expect(page.get_by_role("heading", name="创建工程任务")).to_be_in_viewport(ratio=1)
                self.assert_fits()

        page.get_by_role("button", name="保存草稿").click()
        expect(page.locator(".problem-title input")).to_be_focused()

    def test_bank_folder_and_search_survive_edit_navigation(self):
        self.request(self.student_client, "POST", "/banks", status=201,
                     data={"name": "练习目录", "visibility": "private"})
        page = self.page
        self.login()
        expect(page.locator(".personal-home")).to_be_visible()
        page.goto(self.origin + "/banks")
        folder = page.get_by_role("button", name="练习目录")
        folder.click()
        query = page.get_by_placeholder("搜索题目名称")
        query.fill("订单")
        page.get_by_role("button", name="新建工程任务").click()
        expect(page).to_have_url(self.origin + "/problem-edit")
        page.go_back()
        expect(folder).to_have_attribute("aria-pressed", "true")
        expect(query).to_have_value("订单")
        page.get_by_role("button", name="内置题库", exact=True).click()
        expect(folder).to_have_attribute("aria-pressed", "false")
        expect(page.locator(".stacked-table tbody tr").first).to_contain_text("订单")
        page.reload()
        expect(page.get_by_role("button", name="内置题库", exact=True)).to_have_attribute("aria-pressed", "true")
        self.assert_fits()

    def test_list_error_does_not_look_like_an_empty_result(self):
        page = self.page
        self.login()
        expect(page.locator(".personal-home")).to_be_visible()
        page.route("**/api/v1/api-keys", lambda route: route.fulfill(
            status=503, json={"message": "服务暂不可用"}), times=1)
        page.goto(self.origin + "/developer")
        expect(page.get_by_text("还没有 API 凭证")).to_have_count(0)
        page.get_by_role("button", name="重新加载").click()
        expect(page.get_by_text("还没有 API 凭证")).to_be_visible()

    def test_admin_row_actions_and_monitor_filters(self):
        from backend.auth import BUILTIN_ACCOUNTS

        page = self.page
        username, password = BUILTIN_ACCOUNTS["builtin-admin"][:2]
        self.assertTrue(page.request.post(self.origin + "/api/v1/auth/login",
                                         data={"username": username, "password": password}).ok)
        page.goto(self.origin + "/admin")
        page.get_by_placeholder("搜索账号、用户编号或昵称").fill(self.username)
        row = page.get_by_role("row").filter(has_text=self.username)
        expect(row.get_by_role("button", name="授予教师")).to_be_in_viewport(ratio=1)
        disable = row.get_by_role("button", name="禁用")
        expect(disable).to_be_in_viewport(ratio=1)
        disable.click()
        confirm = page.get_by_role("dialog")
        expect(confirm).to_contain_text(self.username)
        expect(confirm).to_contain_text("禁用")
        confirm.get_by_role("button", name="取消").click()
        page.get_by_placeholder("搜索账号、用户编号或昵称").fill("unmatched-account")
        expect(page.get_by_text("没有匹配的用户")).to_be_visible()
        self.assert_fits()
        page.goto(self.origin + "/monitor")
        expect(page.get_by_role("meter", name="代码执行")).to_be_visible()
        page.get_by_text("原仓完整验证", exact=True).click()
        expect(page.get_by_role("radio", name="原仓完整验证")).to_be_checked()
        self.assert_fits()
        page.goto(self.origin + "/settings/ai")
        expect(page.get_by_role("button", name="保存辅助强度")).to_be_visible()
        self.assert_fits()


class SettingsBrowserTests(BrowserTestCase):
    def test_profile_editor_saves_changes_together_and_logout(self):
        self.login()
        page = self.page
        page.get_by_role("link", name=self.username).click()
        panel = page.get_by_role("tabpanel")
        expect(panel.get_by_role("textbox")).to_have_count(0)
        expect(panel.get_by_role("button")).to_have_count(0)
        expect(page.get_by_text("头像颜色")).to_have_count(0)
        edit = page.get_by_role("link", name="编辑资料")
        expect(edit).to_have_count(1)
        expect(page.locator(".settings-navigation").get_by_role("link", name="编辑资料")).to_be_visible()
        edit.click()
        expect(page).to_have_url(self.origin + "/settings/edit")
        expect(page.get_by_role("dialog")).to_have_count(0)
        nickname = page.get_by_role("textbox", name="昵称")
        save = page.get_by_role("button", name="保存修改")
        expect(nickname).to_have_value(self.username)
        expect(save).to_be_disabled()
        nickname.fill("不保存")
        page.get_by_role("button", name="取消").click()
        expect(page).to_have_url(self.origin + "/settings")
        expect(page.get_by_role("heading", name=self.username)).to_be_visible()
        edit.click()
        expect(nickname).to_have_value(self.username)
        nickname.fill("林晓")
        page.get_by_role("textbox", name="所属班级").fill("软件工程 1 班")
        page.get_by_role("textbox", name="个人简介").fill("在做编程练习")
        page.get_by_text("选择或输入技术标签").click()
        page.get_by_role("option", name="Python").click()
        page.keyboard.press("Escape")
        page.route("**/api/v1/users/me", lambda route: route.fulfill(
            status=503, json={"message": "资料保存暂时不可用"}), times=1)
        save.click()
        expect(page.get_by_text("资料保存暂时不可用")).to_be_visible()
        expect(nickname).to_have_value("林晓")
        expect(page.locator(".profile-link")).to_contain_text(self.username)
        with page.expect_request(lambda req: req.method == "PATCH" and req.url.endswith("/users/me")) as saved:
            save.click()
        self.assertEqual(saved.value.post_data_json, {"nickname": "林晓", "className": "软件工程 1 班",
                                                     "bio": "在做编程练习", "skills": ["Python"]})
        expect(page).to_have_url(self.origin + "/settings")
        expect(page.locator(".profile-link")).to_contain_text("林晓")
        expect(page.locator(".profile-story")).to_contain_text("在做编程练习")
        page.reload()
        for value in ["林晓", "软件工程 1 班", "在做编程练习", "Python"]:
            expect(panel).to_contain_text(value)
        dialog = page.get_by_role("dialog")
        page.get_by_role("tab", name="个人资料").press("ArrowRight")
        expect(page.get_by_role("tab", name="账户安全")).to_be_focused()
        expect(edit).to_be_hidden()
        expect(page.get_by_placeholder("输入当前密码")).to_have_count(0)
        page.get_by_role("button", name="修改密码").click()
        page.get_by_placeholder("8–64 位密码").fill("new-password")
        page.get_by_role("button", name="修改并重新登录").click()
        expect(dialog.get_by_role("alert")).to_have_text("两次输入的新密码不一致")
        dialog.get_by_role("button", name="取消").click()
        page.get_by_role("button", name="退出登录").click()
        expect(page.get_by_placeholder("输入用户名")).to_be_visible()

    def test_dashboard_edit_previews_avatar_without_changing_profile_on_cancel(self):
        self.login()
        page = self.page
        edit = page.get_by_role("link", name="编辑资料")
        edit.click()
        expect(page).to_have_url(self.origin + "/settings/edit")
        page.reload()
        source = page.locator(".profile-landscape").screenshot()
        with page.expect_file_chooser() as picker:
            page.get_by_role("button", name="更换头像").click()
        picker.value.set_files({"name": "avatar.png", "mimeType": "image/png", "buffer": source})
        expect(page.locator(".avatar-upload img")).to_be_visible()
        expect(page.locator(".profile-link img")).to_have_count(0)
        page.get_by_role("button", name="取消").click()
        expect(page).to_have_url(self.origin + "/")
        expect(page.locator(".personal-edit img")).to_have_count(0)
        edit.click()
        page.get_by_role("textbox", name="个人简介").fill("仅修改简介")
        with page.expect_request(lambda req: req.method == "PATCH" and req.url.endswith("/users/me")) as saved:
            page.get_by_role("button", name="保存修改").click()
        self.assertEqual(saved.value.post_data_json, {"bio": "仅修改简介"})
        expect(page.locator(".personal-details")).to_contain_text("仅修改简介")

    def test_avatar_upload_is_persistent_and_private(self):
        self.login()
        page = self.page
        page.get_by_role("link", name="个人设置").click()
        upload = page.get_by_role("button", name="更换头像")
        photo = upload.locator("img")
        source = page.locator(".profile-landscape").screenshot()
        with page.expect_file_chooser() as picker:
            upload.click()
        picker.value.set_files({"name": "avatar.png", "mimeType": "image/png", "buffer": source})
        expect(photo).to_be_visible()
        self.assertEqual(photo.evaluate("img => [img.naturalWidth, img.naturalHeight]"), [256, 256])
        src = photo.get_attribute("src")
        for selector in [".profile-link", ".topbar-actions"]:
            expect(page.locator(selector + " .personal-avatar img")).to_have_attribute("src", src)
        self.assertEqual(self.teacher.get(src).status_code, 404)
        self.assertEqual(self.client.get(src).status_code, 401)
        page.reload()
        expect(photo).to_have_attribute("src", src)
        with page.expect_file_chooser() as picker:
            upload.click()
        picker.value.set_files({"name": "broken.png", "mimeType": "image/png", "buffer": b"broken"})
        expect(page.get_by_text("无法读取图片，请换一张试试")).to_be_visible()
        expect(photo).to_have_attribute("src", src)
        page.get_by_role("link", name="返回个人主页").click()
        expect(page.locator(".personal-edit img")).to_have_attribute("src", src)

    def test_logout_failure_and_already_expired_session(self):
        self.login()
        page = self.page
        page.get_by_role("link", name="个人设置").click()
        page.get_by_role("tab", name="账户安全").click()
        logout = page.get_by_role("button", name="退出登录")
        page.route("**/api/v1/auth/logout", lambda route: route.fulfill(
            status=403, json={"message": "写入请求必须来自当前站点"}), times=1)
        logout.click()
        expect(page.get_by_text("写入请求必须来自当前站点")).to_be_visible()
        expect(logout).to_be_enabled()
        page.context.clear_cookies()
        logout.click()
        expect(page.get_by_placeholder("输入用户名")).to_be_visible()

    def test_settings_and_drawer_at_phone_width(self):
        page = self.page
        page.set_viewport_size({"width": 390, "height": 844})
        self.login()
        page.get_by_role("link", name="个人设置").click()
        expect(page.get_by_role("link", name="返回个人主页")).to_be_in_viewport(ratio=1)
        expect(page.locator(".profile-story")).to_be_in_viewport(ratio=1)
        page.get_by_role("link", name="编辑资料").click()
        page.get_by_role("textbox", name="昵称").fill("长昵称" * 8)
        page.get_by_role("button", name="保存修改").click()
        expect(page.get_by_role("heading", name="长昵称" * 8)).to_be_visible()
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        toggle = page.get_by_role("button", name="展开左侧导航")
        toggle.click()
        nav = page.get_by_role("navigation", name="主导航")
        expect(nav.get_by_role("link")).to_have_text(
            ["个人主页", "探索题库", "考试中心", "我的班级", "学习记录", "排行榜", "开放 API"])
        expect(page.get_by_role("button", name="关闭导航")).to_be_focused()
        page.keyboard.press("Escape")
        expect(toggle).to_be_focused()
        toggle.click()
        nav.get_by_role("link", name="探索题库").click()
        expect(page).to_have_url(self.origin + "/problems")
        expect(toggle).to_have_attribute("aria-expanded", "false")
        page.set_viewport_size({"width": 1366, "height": 768})
        expect(nav.get_by_role("link", name="探索题库")).to_have_attribute("aria-current", "page")
        page.get_by_role("button", name="收起左侧导航").click()
        page.reload()
        expect(toggle).to_have_attribute("aria-expanded", "false")
        toggle.click()
        expect(nav.get_by_role("link", name="探索题库")).to_be_in_viewport()

    def test_management_shortcuts_by_role(self):
        from backend.auth import BUILTIN_ACCOUNTS

        page = self.page
        for role in ("teacher", "admin"):
            with self.subTest(role=role):
                username, password = BUILTIN_ACCOUNTS["builtin-" + role][:2]
                self.assertTrue(page.request.post(self.origin + "/api/v1/auth/login",
                                                 data={"username": username, "password": password}).ok)
                page.set_viewport_size({"width": 1280, "height": 720})
                page.goto(self.origin + "/settings")
                nav = page.get_by_role("navigation", name="主导航")
                expect(nav.get_by_role("link", name="成绩与复核")).to_be_visible()
                expect(nav.get_by_role("link", name="用户与权限")).to_have_count(int(role == "admin"))
                ai = nav.get_by_role("link", name="AI 服务设置")
                expect(ai).to_have_attribute("href", "/settings/ai")
                expect(ai).to_be_in_viewport(ratio=1)
                expect(page.get_by_role("link", name="返回教学工作台")).to_be_in_viewport(ratio=1)
                expect(page.get_by_role("link", name="编辑资料")).to_be_in_viewport(ratio=1)
                page.set_viewport_size({"width": 320, "height": 650})
                page.get_by_role("button", name="展开左侧导航").click()
                expect(ai).to_be_in_viewport(ratio=1)
                nav.get_by_role("link", name="运行监控").click()
                expect(page).to_have_url(self.origin + "/monitor")
