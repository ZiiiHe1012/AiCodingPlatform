from datetime import datetime, timedelta, timezone

from playwright.sync_api import expect

from test.browser_flow import BrowserTestCase


class WorkspaceWindowTests(BrowserTestCase):
    def test_practice_opens_a_separate_full_window_and_reuses_it(self):
        self.login()
        page = self.page
        page.get_by_role("navigation").get_by_role("link", name="探索题库").click()
        link = page.locator('a[href="/workspace/E1001"]').first
        with page.expect_popup() as opened:
            link.click()
        editor = opened.value
        expect(page).to_have_url(self.origin + "/problems")
        expect(editor).to_have_url(self.origin + "/workspace/E1001")
        expect(editor.get_by_label("项目文件编辑器")).to_be_visible()
        expect(editor.locator(".sidebar, .topbar")).to_have_count(0)
        dimensions = editor.locator(".workbench-grid").evaluate("""grid => {
            const r = grid.getBoundingClientRect();
            return [r.width / innerWidth, r.bottom - innerHeight, innerWidth / screen.availWidth];
        }""")
        self.assertGreater(dimensions[0], .98)
        self.assertLess(abs(dimensions[1]), 3)
        self.assertGreater(dimensions[2], .85)
        link.click()
        self.assertEqual(len(page.context.pages), 2)
        back = editor.get_by_role("button", name="返回题库")
        expect(back).to_be_visible()
        with editor.expect_event("close"):
            back.evaluate("button => requestAnimationFrame(() => button.click())")
        expect(page.get_by_role("heading", name="探索题库")).to_be_visible()

    def test_blocked_window_uses_the_full_page_and_mobile_fits(self):
        self.login()
        page = self.page
        page.get_by_role("navigation").get_by_role("link", name="探索题库").click()
        page.evaluate("window.open = () => null")
        page.locator('a[href="/workspace/E1001"]').first.click()
        expect(page).to_have_url(self.origin + "/workspace/E1001")
        expect(page.get_by_label("项目文件资源管理器")).to_be_visible()
        page.set_viewport_size({"width": 1024, "height": 844})
        tree = page.get_by_label("项目文件资源管理器")
        expect(tree).to_be_hidden()
        editor = page.get_by_label("项目文件编辑器")
        editor_width = editor.bounding_box()["width"]
        page.get_by_role("button", name="切换文件资源管理器").click()
        expect(tree).to_be_visible()
        self.assertEqual(editor.bounding_box()["width"], editor_width)
        tree.get_by_text("README.md", exact=True).click()
        expect(tree).to_be_hidden()
        for width in (768, 390):
            page.set_viewport_size({"width": width, "height": 844})
            expect(page.get_by_role("button", name="代码", exact=True)).to_have_attribute("aria-pressed", "true")
            expect(page.get_by_label("项目文件资源管理器")).to_be_hidden()
            editor = page.get_by_label("项目文件编辑器")
            expect(editor).to_be_in_viewport(ratio=1)
            self.assertGreater(editor.bounding_box()["width"], width * .95)
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"))
        page.get_by_role("button", name="返回题库").click()
        expect(page.get_by_role("heading", name="探索题库")).to_be_visible()

    def test_close_and_reenter_exam_keeps_the_draft_writable(self):
        room = self.request(self.teacher, "POST", "/classes", status=201, data={"name":"编辑器验收"})
        self.request(self.student_client, "POST", "/classes/join", data={"code":room["code"]})
        now = datetime.now(timezone.utc)
        exam = self.request(self.teacher, "POST", "/exams", status=201, data={
            "title":"工作台考试", "classId":room["id"], "problemIds":["E1002"], "weights":[100],
            "start":(now-timedelta(minutes=2)).isoformat(),"end":(now+timedelta(hours=1)).isoformat(),
        })
        path = "/exams/"+exam["id"]
        self.request(self.teacher, "POST", path+"/publish", data={})
        self.login()
        page = self.page
        expect(page.get_by_role("link", name=self.username)).to_be_visible()
        page.goto(self.origin+path)
        expect(page.get_by_role("timer")).to_contain_text("剩余")
        page.get_by_text("我已阅读并理解上述考试规则",exact=True).click()
        enter = page.get_by_role("button",name="进入考试")
        with page.expect_popup() as first:
            enter.click()
        editor = first.value
        editor.get_by_role("button", name="订单回调").click()
        expect(editor.get_by_label("项目文件编辑器")).to_be_visible()
        editor.locator(".view-lines").click()
        editor.keyboard.press("ControlOrMeta+a")
        editor.keyboard.insert_text("answer = 42")
        editor.get_by_role("button",name="保存",exact=True).click()
        expect(editor.locator(".editor-status")).to_contain_text("已同步到服务器")
        editor.reload()
        expect(editor.locator(".view-lines")).to_contain_text("answer")
        editor.close()
        page.bring_to_front()
        expect(page.locator(".answer-position")).to_contain_text("上次作答 · 第 1 题")
        with page.expect_popup() as again:
            page.get_by_role("button", name="继续作答", exact=True).click()
        reopened = again.value
        reopened.get_by_role("button", name="订单回调").click()
        expect(reopened.get_by_role("button",name="提交项目")).to_be_enabled(timeout=8000)
        expect(reopened.locator(".view-lines")).to_contain_text("answer")
        expect(reopened.locator(".work-notice")).to_have_count(0)
