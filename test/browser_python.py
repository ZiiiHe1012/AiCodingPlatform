import os
from unittest import skipUnless
from unittest.mock import patch

from playwright.sync_api import expect

from backend import curriculum, evaluation
from backend.core import db
from test.browser_flow import BrowserTestCase


class PythonBrowserTests(BrowserTestCase):
    def test_course_python_projects_run_entirely_in_the_browser(self):
        self.login()
        page = self.page
        expect(page.get_by_role("link", name=self.username)).to_be_visible()
        updated = {p["id"]: (p, fixes) for p, _, fixes in curriculum.projects() if p["id"] in ("E1013", "E1014")}
        with patch("backend.sandbox.execute", side_effect=AssertionError("Unexpected server-side container")) as docker:
            for pid in ("E1002", "E1005", "E1007", "E1008", "E1013", "E1014"):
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
