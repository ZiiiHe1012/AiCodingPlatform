import os
from unittest import skipUnless
from unittest.mock import patch

from playwright.sync_api import expect

from backend import curriculum, evaluation, model_client
from backend.core import db
from test.browser_flow import BrowserTestCase


class PythonBrowserTests(BrowserTestCase):
    def test_course_python_projects_run_entirely_in_the_browser(self):
        self.login()
        page = self.page
        expect(page.get_by_role("link", name=self.username)).to_be_visible()
        updated = {p["id"]: (p, fixes) for p, _, fixes in curriculum.projects(curriculum.PRACTICE / "curriculum")}
        with patch("backend.sandbox.execute", side_effect=AssertionError("Unexpected server-side container")) as docker:
            for pid in ("E1002", "E1005", "E1007", "E1008", "E1013", "E1014", "E1037", "E1038", "E1039"):
                with self.subTest(problem=pid, stage="starter"):
                    page.goto(self.origin + "/workspace/" + pid)
                    page.get_by_role("button", name="检查项目").click()
                    output = page.locator(".run-output pre")
                    expect(output).to_contain_text("退出码 1", timeout=45000)
                    expect(output).to_contain_text("FAILED" if pid in updated else "failed")
                if pid not in updated:
                    continue
                with self.subTest(problem=pid, stage="repaired"):
                    problem, fixes = updated[pid]
                    key = f"/drafts/{self.student_id}:practice-{pid}:{pid}"
                    previous = self.student_client.get("/api/v1" + key)
                    version = previous.get_json()["data"]["version"] if previous.status_code == 200 else 0
                    self.request(self.student_client, "PUT", key, data={
                        "files": {**problem["files"], **fixes}, "activeFile": problem["entryFile"], "version": version})
                    page.reload()
                    page.get_by_role("button", name="检查项目").click()
                    expect(page.locator(".run-output pre")).to_contain_text("退出码 0", timeout=45000)
                    expect(page.locator(".run-output pre")).to_contain_text("OK")
            docker.assert_not_called()

    @skipUnless(os.getenv("CODELAB_VERIFY_UPSTREAM"), "Requires the trusted grading image")
    def test_original_starts_a_full_check_only_on_click(self):
        self.login()
        page = self.page
        expect(page.get_by_role("link", name=self.username)).to_be_visible()
        page.goto(self.origin + "/workspace/E1015")
        with page.expect_popup() as opened:
            page.get_by_role("button", name="个人沙箱").click()
        dialog = opened.value.get_by_role("main", name="个人沙箱")
        button = dialog.get_by_role("button", name="完整验证")
        expect(button).to_be_visible()
        with self.app.app_context():
            self.assertEqual(db().execute("SELECT count(*) FROM evaluation_jobs").fetchone()[0], 0)
        with page.expect_response(lambda r: r.url.endswith("/runs/full-check")) as submitted:
            button.click()
        job = submitted.value.json()["data"]
        self.assertEqual(job["status"], "queued")
        with self.app.app_context():
            self.assertTrue(evaluation.work_once(job["id"]))
        expect(dialog.get_by_label("终端输出")).to_contain_text("退出码 1", timeout=30000)


class LargeProjectBrowserTests(BrowserTestCase):
    def test_catalog_filter_read_only_analysis_and_large_draft_restore(self):
        self.request(self.login_builtin("builtin-admin"), "PUT", "/settings/ai",
                     data={"name": "offline", "url": "https://model.invalid"})
        self.login()
        page = self.page
        page.get_by_role("navigation").get_by_role("link", name="探索题库").click()
        expect(page.locator(".count-badge").first).to_have_text("39")
        page.get_by_role("button", name="xarray").click()
        expect(page.locator(".count-badge").first).to_have_text("1")
        with page.expect_popup() as opened:
            page.get_by_role("link", name="xarray · 重置多重索引后的坐标一致性").click()
        workspace = opened.value
        with workspace.expect_response(lambda r: r.url.endswith("/ai/messages")) as posted:
            workspace.get_by_role("button", name="阅读项目，梳理调用链与改动范围").click()
        self.assertTrue(posted.value.request.post_data_json["analysis_only"])
        actions = [model_client.InvalidModelResponse("cut", 100),
                   ({"action": "finish", "text": "从**索引重置**跟踪坐标变化。"}, 30)]
        with self.app.app_context(), patch.object(model_client, "chat", side_effect=actions):
            self.assertTrue(evaluation.work_once(posted.value.json()["data"]["job_id"]))
        expect(workspace.locator("strong").filter(has_text="索引重置")).to_be_visible()
        editor = workspace.get_by_label("项目文件编辑器")
        editor.locator(".view-lines").click()
        workspace.keyboard.press("ControlOrMeta+Home")
        workspace.keyboard.insert_text("# Review the reset path\n")
        with workspace.expect_response(lambda r: "/drafts/" in r.url and r.request.method == "PUT") as saved:
            workspace.get_by_role("button", name="保存", exact=True).click()
        self.assertEqual(list(saved.value.request.post_data_json["files"]), ["xarray/core/dataset.py"])
        expect(workspace.locator(".editor-status")).to_contain_text("已同步到服务器", timeout=15000)
        with workspace.expect_response(lambda r: "/drafts/" in r.url and r.request.method == "GET") as restored:
            workspace.reload()
        self.assertEqual(list(restored.value.json()["data"]["files"]), ["xarray/core/dataset.py"])
        expect(editor.locator(".view-lines")).to_contain_text("Review", timeout=15000)
        with workspace.expect_popup() as popup:
            workspace.get_by_role("button", name="个人沙箱").click()
        terminal = popup.value
        expect(terminal.get_by_role("button", name="完整验证")).to_be_visible()
        self.assertTrue(terminal.evaluate("""() => {
            const box = document.querySelector('main').getBoundingClientRect();
            return box.x === 0 && box.y === 0 && box.width === innerWidth && box.height === innerHeight;
        }"""))
