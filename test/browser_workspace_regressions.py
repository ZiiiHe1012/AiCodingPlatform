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
