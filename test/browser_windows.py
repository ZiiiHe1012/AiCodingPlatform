from playwright.sync_api import expect

from test.browser_flow import BrowserTestCase


class SandboxWindowTests(BrowserTestCase):
    def open_workspace(self):
        self.login()
        expect(self.page.get_by_role("link", name=self.username)).to_be_visible()
        self.page.goto(self.origin + "/workspace/E1001")
        return self.page.get_by_role("button", name="个人沙箱")

    def test_terminal_history_window_reuse_and_preview_lifecycle(self):
        opener = self.open_workspace()
        self.page.evaluate("""() => {
            const open = window.open;
            window.open = (...args) => { window.features = args[2]; return open.apply(window,args) };
        }""")
        with self.page.expect_popup() as child:
            opener.click()
        terminal = child.value
        expect(terminal).to_have_title("个人沙箱 · 命令终端")
        self.assertTrue(terminal.evaluate("window.opener === null"))
        self.assertTrue(self.page.evaluate("""() => {
            const flags = new URLSearchParams(window.features.replaceAll(',', '&'));
            return +flags.get('width') === screen.availWidth && +flags.get('height') === screen.availHeight;
        }"""))
        self.assertTrue(terminal.evaluate("""() => {
            const box = document.querySelector('main').getBoundingClientRect();
            return box.x === 0 && box.y === 0 && box.width === innerWidth && box.height === innerHeight;
        }"""))
        self.assertGreater(terminal.locator("main").bounding_box()["height"], 500)
        count = len(self.page.context.pages)
        opener.click()
        self.assertEqual(len(self.page.context.pages), count)
        prompt = terminal.get_by_role("textbox", name="终端命令")
        prompt.fill("pwd")
        prompt.press("Enter")
        log = terminal.get_by_role("log", name="终端输出")
        expect(log).to_contain_text("退出码 0")
        prompt.fill("ls")
        prompt.press("ArrowUp")
        expect(prompt).to_have_value("pwd")
        prompt.press("ArrowDown")
        expect(prompt).to_have_value("ls")
        prompt.fill("cls")
        prompt.press("Enter")
        expect(log).not_to_contain_text("退出码 0")
        with terminal.expect_popup() as viewer:
            terminal.get_by_role("button", name="构建网页预览").click()
        preview = viewer.value
        expect(preview).to_have_title("网页预览")
        frame = preview.locator('iframe[title="当前工程的网页预览"]')
        expect(frame).to_have_attribute("sandbox", "allow-scripts")
        expect(preview.frame_locator("iframe").get_by_role("heading", name="客服工单")).to_be_visible()
        self.assertGreater(frame.bounding_box()["height"], preview.evaluate("innerHeight") * .7)
        terminal.get_by_role("button", name="构建网页预览").click()
        self.assertEqual(len(self.page.context.pages), count + 1)
        preview.close()
        with terminal.expect_popup() as reopened:
            terminal.get_by_role("button", name="构建网页预览").click()
        self.page.goto(self.origin + "/problems")
        expect(self.page.get_by_role("heading", name="探索题库", exact=True)).to_be_visible()
        self.assertTrue(terminal.is_closed())
        self.assertTrue(reopened.value.is_closed())

    def test_browser_with_popups_blocked_uses_full_size_dialogs(self):
        opener = self.open_workspace()
        self.page.evaluate("window.open = () => null")
        opener.click()
        terminal = self.page.get_by_role("dialog", name="个人沙箱 · 命令终端")
        expect(terminal.get_by_role("textbox", name="终端命令")).to_be_focused()
        viewport = self.page.viewport_size
        size = terminal.bounding_box()
        self.assertGreaterEqual(size["height"], viewport["height"] - 2)
        self.assertGreaterEqual(size["width"], viewport["width"] - 2)
        terminal.get_by_role("button", name="构建网页预览").click()
        preview = self.page.get_by_role("dialog", name="网页预览")
        expect(preview).to_be_visible()
        expect(self.page.frame_locator('iframe[title="当前工程的网页预览"]').get_by_role("heading", name="客服工单")).to_be_visible()
        preview.get_by_role("button", name="关闭预览").click()
        terminal.get_by_role("button", name="返回编辑器").click()
        expect(self.page.get_by_role("dialog")).to_have_count(0)
        expect(opener).to_be_visible()
