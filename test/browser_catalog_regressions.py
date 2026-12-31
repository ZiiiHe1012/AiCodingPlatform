from playwright.sync_api import expect

from backend.auth import BUILTIN_ACCOUNTS
from test.browser_flow import BrowserTestCase


class CatalogBrowserTests(BrowserTestCase):
    def open_page(self, path, account=None):
        username, password = BUILTIN_ACCOUNTS[account][:2] if account else (self.username, "test-password")
        response = self.page.request.post(self.origin + "/api/v1/auth/login",
                                          data={"username": username, "password": password})
        self.assertTrue(response.ok)
        self.page.goto(self.origin + path)
        return self.page

    def test_http_uuid_fallback_has_version_and_variant_bits(self):
        self.page.add_init_script("delete Crypto.prototype.randomUUID")
        self.page.goto(self.origin + "/login")
        expect(self.page.get_by_placeholder("输入用户名")).to_be_visible()
        ids = self.page.evaluate("Array.from({length: 16}, () => crypto.randomUUID())")
        self.assertEqual(len(set(ids)), 16)
        for value in ids:
            self.assertRegex(value, r"^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$")
