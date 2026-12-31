from playwright.sync_api import expect

from test.browser_flow import BrowserTestCase


class ResumeBrowserTests(BrowserTestCase):
    def test_practice_continue_restart_and_restore(self):
        self.login()
        page = self.page
        expect(page.get_by_role("link", name=self.username)).to_be_visible()
        page.goto(self.origin + "/workspace/E1002")
        status = page.locator(".editor-status")
        banner = page.get_by_role("region", name="上次作答")
        expect(status).to_contain_text("已同步到服务器")
        expect(banner).to_have_count(0)
        editor = page.get_by_label("项目文件编辑器").locator(".view-lines")
        editor.click()
        page.keyboard.press("ControlOrMeta+a")
        page.keyboard.insert_text("checkpoint = 123")
        page.get_by_role("button", name="验证说明", exact=True).click()
        page.locator(".explanation-editor textarea").first.fill("First attempt")
        page.get_by_role("button", name="保存", exact=True).click()
        expect(status).to_contain_text("已同步到服务器")
        page.reload()
        expect(banner).to_be_visible()
        expect(editor).to_contain_text("checkpoint")
        page.set_viewport_size({"width": 390, "height": 844})
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"))
        banner.get_by_role("button", name="继续作答").click()
        expect(banner).to_have_count(0)
        page.set_viewport_size({"width": 1440, "height": 960})
        page.get_by_role("button", name="草稿历史").click()
        page.get_by_role("button", name="从头开始", exact=True).click()
        page.get_by_role("dialog").get_by_role("button", name="取消").click()
        expect(editor).to_contain_text("checkpoint")
        page.reload()
        banner.get_by_role("button", name="从头开始").click()
        page.get_by_role("button", name="确认从头开始").click()
        expect(status).to_contain_text("已恢复初始项目")
        expect(editor).not_to_contain_text("checkpoint")
        page.reload()
        expect(status).to_contain_text("已同步到服务器")
        expect(banner).to_have_count(0)
        page.get_by_role("button", name="草稿历史").click()
        page.get_by_role("button", name="恢复此版本").first.click()
        page.get_by_role("dialog").get_by_role("button", name="确定").click()
        expect(editor).to_contain_text("checkpoint")
        page.get_by_role("button", name="验证说明", exact=True).click()
        expect(page.locator(".explanation-editor textarea").first).to_have_value("First attempt")

    def test_resume_last_question_and_restart_the_paper(self):
        room = self.request(self.teacher, "POST", "/classes", data={"name": "Drafts"}, status=201)
        self.request(self.student_client, "POST", "/classes/join", data={"code": room["code"]})
        paper = self.request(self.teacher, "POST", "/exams", status=201, data={
            "title": "Drafts", "classId": room["id"], "problemIds": ["E1002", "E1001"],
            "weights": [50, 50], "durationMinutes": 60})
        root = "/exams/" + paper["id"]
        self.request(self.teacher, "POST", root + "/publish", data={})
        lease = self.request(self.student_client, "POST", root + "/sessions", data={"client_id": "first"})
        headers = {"X-Exam-Session": lease["session_id"]}
        for pid in paper["problemIds"]:
            self.request(self.student_client, "PUT", f"/drafts/{self.student_id}:{paper['id']}:{pid}", headers=headers, data={
                "activeFile": "draft.py", "files": {"draft.py": "previous = 123"}, "version": 0})
        self.request(self.student_client, "DELETE", root + "/sessions", headers=headers)
        self.login()
        page = self.page
        expect(page.get_by_role("link", name=self.username)).to_be_visible()
        page.goto(self.origin + root)
        page.get_by_text("我已阅读并理解上述考试规则", exact=True).click()
        with page.expect_popup() as popup:
            page.get_by_role("button", name="继续作答", exact=True).click()
        editor = popup.value
        last = editor.get_by_role("button", name="工单协作台")
        expect(last).to_contain_text("上次作答")
        last.click()
        expect(editor).to_have_url(self.origin + "/workspace/E1001?exam=" + paper["id"])
        expect(editor.locator(".view-lines")).to_contain_text("previous")
        editor.get_by_role("button", name="从头开始", exact=True).click()
        editor.get_by_text("重做整卷（2题）").click()
        editor.get_by_role("button", name="确认重做整卷").click()
        expect(editor).to_have_url(self.origin + "/workspace/E1002?exam=" + paper["id"])
        expect(editor.get_by_label("项目文件编辑器")).to_be_visible()
        expect(editor.get_by_role("region", name="上次作答")).to_have_count(0)
        summary = self.request(self.student_client, "GET", root + "/answer-summary")
        self.assertFalse(any(item["answered"] for item in summary["items"]))
        self.assertEqual(summary["versions"], {"E1002": 2, "E1001": 2})
