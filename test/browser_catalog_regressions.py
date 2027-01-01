from playwright.sync_api import expect

from backend.auth import BUILTIN_ACCOUNTS
from backend.core import db, now
from test.browser_flow import BrowserTestCase
from test.test_catalog_versions import project_data


class CatalogBrowserTests(BrowserTestCase):
    def open_page(self, path, account=None):
        username, password = BUILTIN_ACCOUNTS[account][:2] if account else (self.username, "test-password")
        response = self.page.request.post(self.origin + "/api/v1/auth/login",
                                          data={"username": username, "password": password})
        self.assertTrue(response.ok)
        self.page.goto(self.origin + path)
        return self.page

    def test_admin_scroll_and_search_reach_accounts_beyond_the_first_page(self):
        with self.app.app_context():
            db().executemany("INSERT INTO users(id,username,nickname,password_hash,joined_at) VALUES(?,?,?,'-',?)",
                             [(f"member-{i}", f"zz_user_{i:03}", f"同学{i}", now()) for i in range(80)])
            db().commit()
        page = self.open_page("/admin", "builtin-admin")
        rows = page.locator("tbody tr")
        expect(rows).to_have_count(50)
        rows.last.scroll_into_view_if_needed()
        expect(rows.last).to_contain_text("同学79")
        search = page.get_by_placeholder("搜索账号、用户编号或昵称")
        search.fill("ZZ_user_079")
        expect(rows).to_have_count(1)
        expect(rows.first).to_contain_text("同学79")
        search.fill("%")
        expect(page.get_by_text("没有匹配的用户")).to_be_visible()

    def test_teacher_writes_one_solution_on_the_existing_problem_form(self):
        room = self.request(self.teacher, "POST", "/classes", data={"name": "课堂示例"}, status=201)
        self.request(self.student_client, "POST", "/classes/join", data={"code": room["code"]})
        bank = self.request(self.teacher, "POST", "/banks", status=201, data={
            "name": "课堂共享", "visibility": "class", "class_id": room["id"]})
        project = self.request(self.teacher, "POST", "/problems", status=201,
                               data={**project_data(), "bank_id": bank["id"]})
        path = "/problem-edit/" + project["id"]
        page = self.open_page(path, "builtin-teacher")
        page.get_by_role("button", name="验收与评分").click()
        solution = "## 解题思路\n\n从冰点和沸点推算斜率。"
        page.get_by_label("参考题解").fill(solution)
        page.get_by_role("button", name="环境与发布").click()
        page.get_by_role("button", name="保存并预检").click()
        page.get_by_role("button", name="发布任务").click()
        expect(page.get_by_role("heading", name="题库管理")).to_be_visible()
        page.goto(self.origin + path)
        page.get_by_role("button", name="验收与评分").click()
        expect(page.get_by_label("参考题解")).to_have_value(solution)
        self.open_page("/workspace/" + project["id"])
        expect(page.locator(".statement-body")).not_to_contain_text("推算斜率")
        page.get_by_role("button", name="参考题解").click()
        expect(page.locator(".solution")).to_contain_text("推算斜率")

    def test_http_uuid_fallback_has_version_and_variant_bits(self):
        self.page.add_init_script("delete Crypto.prototype.randomUUID")
        self.page.goto(self.origin + "/login")
        expect(self.page.get_by_placeholder("输入用户名")).to_be_visible()
        ids = self.page.evaluate("Array.from({length: 16}, () => crypto.randomUUID())")
        self.assertEqual(len(set(ids)), 16)
        for value in ids:
            self.assertRegex(value, r"^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$")

    def test_failed_login_then_edit_and_reload_class_name(self):
        page = self.page
        page.goto(self.origin + "/login")
        page.get_by_placeholder("输入用户名").fill(self.username)
        page.get_by_placeholder("输入密码").fill("invalid-password")
        page.get_by_role("button", name="登录", exact=True).click()
        expect(page.get_by_text("用户名或密码不正确")).to_be_visible()
        page.get_by_placeholder("输入密码").fill("test-password")
        page.get_by_role("button", name="登录", exact=True).click()
        expect(page.locator(".personal-home")).to_be_visible()
        page.goto(self.origin + "/settings")
        edit = page.get_by_role("link", name="编辑资料")
        edit.click()
        field = page.get_by_placeholder("填写你所属的班级")
        field.fill("软件测试二班")
        page.get_by_role("button", name="保存修改").click()
        expect(page.get_by_text("个人资料已保存")).to_be_visible()
        expect(page.get_by_text("软件测试二班", exact=True)).to_be_visible()
        page.reload()
        edit.click()
        expect(field).to_have_value("软件测试二班")

    def test_create_private_bank_and_reopen_it_after_refresh(self):
        page = self.open_page("/banks")
        page.get_by_role("button", name="新建题库", exact=True).click()
        dialog = page.get_by_role("dialog", name="新建题库")
        create = dialog.get_by_role("button", name="创建题库")
        expect(create).to_be_disabled()
        dialog.locator("input").first.fill("实验题库")
        create.click()
        expect(page.get_by_text("题库已创建")).to_be_visible()
        page.reload()
        page.get_by_role("button", name="实验题库").click()
        expect(page.get_by_placeholder("搜索题目名称")).to_be_visible()

    def test_search_whitespace_does_not_hide_the_matching_problem(self):
        page = self.open_page("/problems")
        search = page.locator(".search-input input")
        search.fill("   E1002   ")
        rows = page.locator("tbody tr")
        expect(rows).to_have_count(1)
        expect(rows.first).to_contain_text("E1002")
        search.fill("   ")
        expect(rows.nth(1)).to_be_visible()

    def test_declining_invitation_preview_does_not_enroll_student(self):
        room = self.request(self.teacher, "POST", "/classes", status=201, data={"name": "预览班"})
        page = self.open_page("/classes")
        page.get_by_role("button", name="通过邀请码加入").click()
        page.get_by_placeholder("输入教师提供的邀请码，如 SE2026").fill(room["code"])
        page.get_by_role("button", name="确认邀请码").click()
        prompt = page.locator(".el-message-box")
        expect(prompt).to_contain_text("预览班")
        prompt.get_by_role("button", name="取消").click()
        expect(prompt).to_be_hidden()
        self.assertEqual(self.request(self.student_client, "GET", "/classes"), [])

    def test_phone_width_reflows_catalog_and_keeps_search_usable(self):
        self.page.set_viewport_size({"width": 375, "height": 812})
        page = self.open_page("/problems")
        search = page.locator(".search-input input")
        search.fill("E1002")
        expect(page.locator("tbody tr")).to_have_count(1)
        expect(search).to_be_in_viewport()
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))

    def test_new_url_search_takes_precedence_over_cached_catalog_filter(self):
        page = self.open_page("/problems")
        query = page.locator(".search-input input")
        query.fill("E1001")
        expect(page.locator("tbody tr").first).to_contain_text("E1001")
        page.reload()
        expect(query).to_have_value("E1001")
        page.goto(self.origin + "/problems?q=E1002")
        expect(query).to_have_value("E1002")
        expect(page.locator("tbody tr").first).to_contain_text("E1002")
