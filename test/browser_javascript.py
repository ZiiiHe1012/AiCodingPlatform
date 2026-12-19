import json
import subprocess
import tempfile
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]


class StaticRuntime(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Embedder-Policy", "credentialless")
        super().end_headers()

    def log_message(self, *args):
        pass


class BrowserJavaScriptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        output = tempfile.TemporaryDirectory()
        cls.addClassCleanup(output.cleanup)
        subprocess.run(["node", "--input-type=module", "-e", """
            import { build } from 'vite';
            await build({configFile:false,logLevel:'error', build:{
              outDir:process.argv[1],rollupOptions:{input:'src/browser/javascript.ts',
                preserveEntrySignatures:'strict',output:{entryFileNames:'runtime.js'}}}});
        """, output.name], cwd=ROOT / "source", check=True)
        Path(output.name, "index.html").write_text("<title>Local classroom runner</title>")
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(StaticRuntime, directory=output.name))
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(server.server_close)
        cls.addClassCleanup(thread.join)
        cls.addClassCleanup(server.shutdown)
        cls.origin = f"http://127.0.0.1:{server.server_port}"
        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        cls.browser = playwright.chromium.launch(channel="chrome")
        cls.addClassCleanup(cls.browser.close)
        cls.tasks = {p["id"]: p["files"] for p in json.loads((ROOT / "backend/practice/catalog_seed.json").read_text()) if "package.json" in p["files"]}

    def setUp(self):
        self.page = self.browser.new_page()
        self.addCleanup(self.page.close)
        self.requests = []

        def classroom_only(route):
            self.requests.append(route.request.url)
            if route.request.url.startswith(self.origin + "/"):
                route.continue_()
            else:
                route.abort()

        self.page.route("**/*", classroom_only)
        self.page.goto(self.origin)
        self.page.evaluate("async()=>{window.runtime=await import('/runtime.js')}")

    def run_tests(self, files):
        return self.page.evaluate("files=>runtime.runJavaScript(files)", files)

    def preview(self, files, pid):
        self.page.evaluate("""async ({files,pid})=>{
            const html=await runtime.buildJavaScriptPreview(files,pid);
            document.querySelector('#preview')?.remove();
            const frame=document.createElement('iframe'); frame.id='preview'; frame.sandbox='allow-scripts';
            frame.srcdoc=html; document.body.append(frame);
        }""", {"files": files, "pid": pid})
        return self.page.frame_locator("#preview")

    def test_public_tests_use_current_files_and_run_offline(self):
        for pid, files in self.tasks.items():
            with self.subTest(pid=pid):
                result = self.run_tests(files)
                self.assertEqual(result["code"], 1, result)
                self.assertIn("× ", result["output"])
                self.assertIn("tests/project.test.ts", result["output"])
        files = dict(self.tasks["E1001"])
        files["src/tickets.ts"] = files["src/tickets.ts"].replace(
            "return { ...ticket, ...changes };",
            "if(changes.status==='active' && !ticket.assignee) throw Error('assign first'); return { ...ticket, ...changes };")
        result = self.run_tests(files)
        self.assertEqual(result["code"], 0, result)
        self.assertIn("✓ 未指派不可开始处理", result["output"])
        self.assertFalse(any(urlsplit(url).netloc != urlsplit(self.origin).netloc for url in self.requests))

    def test_vue_projects_render_and_interact_in_the_browser(self):
        for pid, title in [("E1001", "客服工单"), ("E1006", "客户搜索"), ("E1012", "销售概览")]:
            frame = self.preview(self.tasks[pid], pid)
            expect(frame.get_by_role("heading", name=title, exact=True)).to_be_visible()
        files = dict(self.tasks["E1001"])
        files["src/App.vue"] = files["src/App.vue"].replace(
            "<main>", """<main><button @click="selected='extra'">选择测试工单</button><p v-if="selected==='extra'">已选择测试工单</p>""")
        frame = self.preview(files, "E1001")
        frame.get_by_role("button", name="选择测试工单").click()
        expect(frame.get_by_text("已选择测试工单")).to_be_visible()

    def test_opaque_execution_and_exam_network_policy(self):
        files = {"package.json": '{"scripts":{"test":"vitest run"}}', "tests/isolation.test.ts": """
          import { it, expect } from 'vitest'
          it('isolates origin and connections', async () => {
            expect(self.origin).toBe('null')
            expect(typeof indexedDB).toBe('object')
            await expect(fetch('ORIGIN/credentials')).rejects.toThrow()
          })
        """.replace("ORIGIN", self.origin)}
        result = self.run_tests(files)
        self.assertEqual(result["code"], 0, result)
        self.assertNotIn(self.origin + "/credentials", self.requests)
        refused = self.page.evaluate("files=>runtime.runJavaScript(files,'node --version',undefined,false)", files)
        self.assertNotEqual(refused["code"], 0)
        self.assertIn("封闭考试", refused["output"])
        self.assertFalse(any("stackblitz" in url for url in self.requests))
        files = {"index.html": """<p id="result"></p><script>try { document.querySelector('#result').textContent=parent.document.title }
            catch(error) {document.querySelector('#result').textContent=error.name}</script>"""}
        expect(self.preview(files, "preview").get_by_text("SecurityError")).to_be_visible()


if __name__ == "__main__":
    unittest.main()
