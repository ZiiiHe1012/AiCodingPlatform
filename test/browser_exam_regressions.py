from playwright.sync_api import expect

from backend.auth import BUILTIN_ACCOUNTS
from backend.core import db
from test.browser_flow import BrowserTestCase


class ExamPageTests(BrowserTestCase):
    def open_page(self, path, account=None):
        username, password = BUILTIN_ACCOUNTS[account][:2] if account else (self.username, "test-password")
        response = self.page.request.post(self.origin + "/api/v1/auth/login",
                                          data={"username": username, "password": password})
        self.assertTrue(response.ok)
        self.page.goto(self.origin + path)
        return self.page

    def paper(self, **settings):
        room = self.request(self.teacher, "POST", "/classes", data={"name": "成绩班"}, status=201)
        self.request(self.student_client, "POST", "/classes/join", data={"code": room["code"]})
        paper = self.request(self.teacher, "POST", "/exams", status=201, data={
            "title": "项目测验", "classId": room["id"], "durationMinutes": 30,
            "problemIds": ["E1002"], "weights": [100], **settings,
        })
        path = "/exams/" + paper["id"]
        self.request(self.teacher, "POST", path + "/publish", data={})
        return path

    def test_entry_requires_explicit_rule_acceptance_on_each_visit(self):
        page = self.open_page(self.paper())
        enter = page.get_by_role("button", name="进入考试", exact=True)
        expect(enter).to_be_disabled()
        page.get_by_text("我已阅读并理解上述考试规则", exact=True).click()
        expect(enter).to_be_enabled()
        page.reload()
        expect(enter).to_be_disabled()

    def test_reconnect_reacquires_expired_session_before_syncing(self):
        exam = self.paper().split("/")[-1]
        page = self.open_page("/workspace/E1002?exam=" + exam)
        expect(page.locator(".editor-status")).to_contain_text("已同步到服务器")
        page.get_by_role("button", name="验证说明", exact=True).click()
        page.context.set_offline(True)
        page.locator(".explanation-editor textarea").first.fill("重连后自动恢复同步")
        with self.app.app_context():
            db().execute("DELETE FROM leases WHERE exam_id=?", (exam,))
            db().commit()
        with page.expect_response(lambda r: "/drafts/" in r.url and r.request.method == "PUT") as saved:
            page.context.set_offline(False)
        self.assertEqual(saved.value.status, 200)
        draft = self.request(self.student_client, "GET", f"/exams/{exam}/drafts/E1002")
        self.assertEqual(draft["explanation"], "重连后自动恢复同步")

    def test_history_fetches_more_on_scroll_and_opens_an_old_report(self):
        old = self.request(self.student_client, "POST", "/submissions", status=202,
                           data={"problem_version_id": "E1002", "files": {"app.py": "pass"}},
                           headers={"Idempotency-Key": "old-report"})
        with self.app.app_context():
            db().executemany("""INSERT INTO submissions(id,user_id,problem_id,kind,status,created_at,payload)
                SELECT ?,user_id,problem_id,kind,status,created_at,payload FROM submissions WHERE id=?""",
                             [(f"recent-{i}", old["id"]) for i in range(51)])
            db().commit()
        page = self.open_page("/reports")
        expect(page.locator(".history-row")).to_have_count(50)
        expect(page.locator(".report-history .count-badge")).to_have_text("52")
        page.locator(".history-list").evaluate("list => list.scrollTop = list.scrollHeight")
        expect(page.locator(".history-row")).to_have_count(52)
        page.locator(".history-row").last.click()
        expect(page.locator(".submission-id")).to_have_text(old["id"])
        page.reload()
        expect(page.locator(".submission-id")).to_have_text(old["id"])

    def test_exam_without_answers_does_not_display_unrelated_reports(self):
        path = self.paper()
        page = self.open_page("/reports?exam=" + path.split("/")[-1])
        expect(page.get_by_text("本场考试暂无可查看的答卷报告")).to_be_visible()
        expect(page.get_by_text("申请复核", exact=True)).to_have_count(0)

    def test_teacher_sees_unsubmitted_participant_without_a_numeric_grade(self):
        self.paper()
        page = self.open_page("/grades", "builtin-teacher")
        row = page.get_by_role("row").filter(has_text=self.username)
        expect(row).to_contain_text("未交卷")
        expect(row.get_by_text("0", exact=True)).to_have_count(0)

    def test_no_rankings_before_publication_and_no_student_freeze_control(self):
        self.paper(leaderboard=True)
        page = self.open_page("/leaderboard")
        expect(page.locator(".el-empty")).to_contain_text("榜单")
        expect(page.get_by_text("封存榜单")).to_have_count(0)

    def test_audit_tab_displays_the_change_reason_and_target(self):
        admin = self.login_builtin("builtin-admin")
        self.request(admin, "PATCH", f"/admin/users/{self.student_id}/role",
                     data={"role": "teacher", "reason": "担任助教"})
        page = self.open_page("/admin", "builtin-admin")
        page.get_by_text("操作审计", exact=True).click()
        row = page.get_by_role("row").filter(has_text="担任助教")
        expect(row).to_contain_text(self.student_id)
        expect(row).to_contain_text("student → teacher")

    def test_created_api_secret_is_never_shown_again_after_reload(self):
        page = self.open_page("/developer")
        page.get_by_role("button", name="创建凭证").click()
        dialog = page.get_by_role("dialog")
        dialog.get_by_placeholder("例如：课程练习工具").fill("浏览器凭证")
        dialog.get_by_role("button", name="创建凭证").click()
        secret = page.locator(".secret-value").inner_text()
        self.assertTrue(secret.startswith("cl_"))
        page.get_by_role("button", name="我已保存").click()
        page.reload()
        expect(page.get_by_role("row").filter(has_text="浏览器凭证")).to_be_visible()
        self.assertNotIn(secret, page.locator("body").inner_text())

    def test_monitor_refresh_recovers_from_a_transient_request_failure(self):
        page = self.page
        page.route("**/admin/tasks*", lambda route: route.abort(), times=1)
        self.open_page("/monitor", "builtin-admin")
        page.get_by_role("button", name="重新加载").click(timeout=5000)
        expect(page.get_by_text("暂无任务", exact=True)).to_be_visible()
        expect(page.locator(".capacity").first).to_be_visible()

    def test_exam_detail_shows_the_frozen_strength_and_context(self):
        page = self.open_page(self.paper(aiStrength="medium", aiContext="当前文件"))
        expect(page.get_by_text("当前文件 · 中档 · 详细指导", exact=True)).to_be_visible()
        expect(page.get_by_text("高档 · 自主改码")).to_have_count(0)
