from unittest.mock import patch

from playwright.sync_api import expect

from backend import evaluation, model_client
from test.browser_flow import BrowserTestCase


class WorkspaceRegressionTests(BrowserTestCase):
    def open_workspace(self, pid="E1002"):
        self.login()
        expect(self.page.locator(".personal-home")).to_be_visible()
        self.page.goto(self.origin + "/workspace/" + pid)
        expect(self.page.locator(".monaco-editor").first).to_be_visible(timeout=15000)
        return self.page

    def save_draft(self, filename, content, version=0):
        path = f"/drafts/{self.student_id}:practice-E1002:E1002"
        return self.request(self.student_client, "PUT", path, data={
            "files": {filename: content}, "activeFile": filename, "version": version,
        })

    def test_draft_history_only_offers_restore_for_older_versions(self):
        self.save_draft("app/payments.py", "old_value = 1")
        self.save_draft("app/payments.py", "latest_value = 2", 1)
        page = self.open_workspace()
        expect(page.locator(".view-lines").first).to_contain_text("latest_value")
        page.get_by_role("button", name="草稿历史", exact=True).click()
        expect(page.get_by_role("button", name="恢复此版本")).to_have_count(1)

    def test_corrupted_pane_storage_falls_back_to_valid_columns(self):
        self.page.add_init_script("localStorage.setItem('codelab-pane-sizes', '{broken')")
        page = self.open_workspace()
        columns = page.locator(".workbench-grid").evaluate("el => el.style.gridTemplateColumns")
        for size in ("21fr", "56fr", "23fr"):
            self.assertIn(size, columns)
        expect(page.locator(".pane-divider")).to_have_count(2)

    def test_uppercase_python_extension_selects_python_language(self):
        self.save_draft("NOTES.PY", "def example(): return True")
        page = self.open_workspace()
        expect(page.locator(".view-lines").first).to_contain_text("example")
        # Python tokenization separates the keyword from the identifier, unlike plain text.
        tokens = page.locator(".view-lines .view-line").first.locator("span > span")
        expect(tokens.first).to_have_text("def")
        expect(tokens.nth(1)).to_be_visible()

    def test_python_terminal_does_not_offer_web_preview_for_nonweb_task(self):
        page = self.open_workspace()
        with page.expect_popup() as opened:
            page.get_by_role("button", name="个人沙箱").click()
        terminal = opened.value.get_by_role("main", name="个人沙箱")
        expect(terminal.get_by_label("终端命令")).to_be_visible()
        expect(terminal.get_by_role("button", name="构建网页预览")).to_have_count(0)

    def ask(self, replies):
        admin = self.login_builtin("builtin-admin")
        self.request(admin, "PUT", "/settings/ai", data={"name": "offline", "url": "https://model.invalid"})
        self.save_draft("app/payments.py", "def total(): return 0")
        page = self.open_workspace()
        page.get_by_placeholder("描述你的问题…").fill("检查当前返回值")
        with page.expect_response(lambda r: r.url.endswith("/ai/messages")) as sent:
            page.get_by_role("button", name="发送 AI 消息").click()
        job_id = sent.value.json()["data"]["job_id"]
        with self.app.app_context(), patch.object(model_client, "chat", side_effect=replies):
            self.assertTrue(evaluation.work_once(job_id))
        expect(page.locator(".ai-header .assistant-mark")).to_have_attribute("data-state", "done")
        return page

    def test_dismissing_suggestion_preserves_saved_work(self):
        edit = {"action": "edit", "file": "app/payments.py", "before": "return 0", "after": "return 7"}
        page = self.ask([(edit, 3), ({"action": "finish", "text": "已生成修改建议。"}, 4)])
        page.get_by_role("button", name="预览文件建议").click()
        dialog = page.get_by_role("dialog", name="确认应用 AI 建议")
        expect(dialog).to_contain_text("return 7")
        page.keyboard.press("Escape")
        expect(dialog).to_be_hidden()
        page.reload()
        expect(page.locator(".view-lines").first).to_contain_text("return 0")

    def test_chinese_markdown_preserves_inline_code_and_nested_emphasis(self):
        text = "请**检查金额**再提交。\n\n- 使用 `total()`\n- 补充**测试**"
        page = self.ask([({"action": "finish", "text": text}, 5)])
        result = page.locator(".chat-markdown").last
        expect(result.locator("strong")).to_have_text(["检查金额", "测试"])
        expect(result.locator("li")).to_have_count(2)
        expect(result.locator("li code")).to_have_text("total()")

    def test_javascript_browser_check_reports_the_failed_public_test_without_submitting(self):
        page = self.open_workspace("E1001")
        with page.expect_response(lambda r: r.url.endswith("/runs")) as sent:
            page.get_by_role("button", name="检查项目").click()
        self.assertIs(sent.value.request.post_data_json["browser"], True)
        output = page.locator(".run-output pre")
        expect(output).to_contain_text("tests/project.test.ts", timeout=90000)
        expect(output).to_contain_text("退出码 1")
        self.assertEqual(self.request(self.student_client, "GET", "/submissions"), [])

    def test_python_browser_check_reports_student_assertion_without_server_docker(self):
        self.save_draft("tests/test_sample.py", "import unittest\nclass Test(unittest.TestCase):\n"
                        "    def test_sample(self): self.fail('sample-assertion')")
        page = self.open_workspace()
        with patch("backend.sandbox.execute") as docker:
            page.get_by_role("button", name="检查项目").click()
            output = page.locator(".run-output pre")
            expect(output).to_contain_text("sample-assertion", timeout=60000)
            expect(output).to_contain_text("退出码 1")
            docker.assert_not_called()

    def test_return_from_separate_editor_keeps_filtered_catalog_open(self):
        self.login()
        page = self.page
        expect(page.locator(".personal-home")).to_be_visible()
        page.goto(self.origin + "/problems?q=E1002")
        with page.expect_popup() as popup:
            page.locator('a[href="/workspace/E1002"]').first.click()
        editor = popup.value
        with editor.expect_event("close"):
            editor.get_by_role("button", name="返回题库").click()
        expect(page.locator(".search-input input")).to_have_value("E1002")
        expect(page.locator("tbody tr")).to_have_count(1)

    def test_closing_preview_does_not_close_terminal_or_editor(self):
        page = self.open_workspace("E1001")
        with page.expect_popup() as opened:
            page.get_by_role("button", name="个人沙箱").click()
        terminal = opened.value
        with terminal.expect_popup() as preview:
            terminal.get_by_role("button", name="构建网页预览").click()
        expect(preview.value.get_by_role("main", name="网页预览")).to_be_visible()
        preview.value.close()
        expect(terminal.get_by_label("终端命令")).to_be_enabled()
        expect(page.locator(".monaco-editor").first).to_be_visible()

    def test_cancelling_restart_keeps_the_resumed_draft_after_reload(self):
        self.save_draft("app/payments.py", "saved_example = 17")
        page = self.open_workspace()
        expect(page.locator(".view-lines").first).to_contain_text("saved_example")
        page.get_by_role("button", name="从头开始", exact=True).first.click(timeout=5000)
        dialog = page.get_by_role("dialog", name="从头开始")
        dialog.get_by_role("button", name="取消").click()
        page.reload()
        expect(page.locator(".view-lines").first).to_contain_text("saved_example")
