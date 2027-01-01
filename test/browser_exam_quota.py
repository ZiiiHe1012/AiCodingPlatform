from playwright.sync_api import expect

from backend.auth import BUILTIN_ACCOUNTS
from backend.core import db
from test.browser_flow import BrowserTestCase


class BrowserExamQuota(BrowserTestCase):
    def test_unlimited_and_independent_caps(self):
        room = self.request(self.teacher, "POST", "/classes", data={"name": "Quota"}, status=201)
        self.request(self.student_client, "POST", "/classes/join", data={"code": room["code"]})
        self.request(self.login_builtin("builtin-admin"), "PUT", "/settings/ai",
                     data={"name": "offline", "url": "https://model.invalid", "key": "offline"})
        page = self.page
        page.set_default_timeout(10000)
        username, password = BUILTIN_ACCOUNTS["builtin-teacher"][:2]
        self.assertTrue(page.request.post(self.origin + "/api/v1/auth/login",
                                         data={"username": username, "password": password}).ok)
        page.goto(self.origin + "/exams/new")
        page.get_by_placeholder("例如：AI Coding · 项目迭代测评").fill("Quota")
        page.get_by_text("发布后立即开始", exact=True).click()
        page.get_by_role("button", name="下一步").click()
        page.locator(".selection-table .el-checkbox").first.click()
        boxes = page.locator(".quota-field .el-checkbox")
        for i, value in enumerate(["501", "2000001"]):
            expect(boxes.nth(i).locator("input")).to_be_checked()
            boxes.nth(i).click()
            ctrl = page.locator(".quota-field").nth(i).get_by_role("spinbutton")
            ctrl.fill(value)
            ctrl.press("Tab")
            expect(ctrl).to_have_value(value)
            boxes.nth(i).click()
        page.get_by_role("button", name="下一步").click()
        expect(page.locator(".summary-rule")).to_contain_text("调用次数无上限 · Token无上限")
        page.get_by_role("button", name="保存草稿").click()
        expect(page.get_by_text("调用次数无上限 · Token无上限", exact=False)).to_be_visible()
        page.get_by_role("button", name="编辑草稿").click()
        expect(page.get_by_placeholder("例如：AI Coding · 项目迭代测评")).to_have_value("Quota")
        page.get_by_role("button", name="下一步").click()
        for i in range(2):
            expect(boxes.nth(i).locator("input")).to_be_checked()
        page.get_by_role("button", name="下一步").click()
        with page.expect_response(lambda r: r.url.endswith("/publish?view=summary") and r.request.method == "POST") as result:
            page.get_by_role("button", name="确认发布考试").click()
        self.assertTrue(result.value.ok)
        self.assertNotIn("files", result.value.json()["data"]["snapshots"][0])
        expect(page.get_by_role("row").filter(has_text=self.username)).to_contain_text("未进入")
        expect(page.get_by_role("heading", name="Quota", level=1)).to_be_visible()
        exam, = self.request(self.student_client, "GET", "/exams")
        self.assertEqual((exam["requests"], exam["tokens"]), (0, 0))
        with self.app.app_context():
            db().execute("INSERT INTO evaluation_usage VALUES(?,?,501,2000001)", (self.student_id, exam["id"]))
            db().commit()
        self.assertTrue(page.request.post(self.origin + "/api/v1/auth/login",
                                         data={"username": self.username, "password": "test-password"}).ok)
        page.goto(self.origin + "/workspace/" + exam["problemIds"][0] + "?exam=" + exam["id"])
        expect(page.locator(".ai-budget")).to_contain_text("已用 501 次 · 无上限")
        expect(page.locator(".ai-budget")).to_contain_text("2,000,001 / 无上限")
        expect(page.get_by_placeholder("描述你的问题…")).to_be_enabled()
        expect(page.locator(".ai-budget .el-progress")).to_have_count(0)
