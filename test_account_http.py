"""Exercise the same HTTP routes used by the browser without a live account."""
import http.client
import json
import tempfile
import threading
import unittest
from contextlib import ExitStack
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit
from unittest.mock import patch

import server
from zhihu_auth import ZhihuAuth
from rankings import Rankings


class AccountFlow(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        testdir = stack.enter_context(tempfile.TemporaryDirectory())
        self.origin = "https://project.example"
        auth = ZhihuAuth(app_id="test-app", app_key="test-key", redirect_uri=self.origin + "/chazheju/auth/callback")
        for name, value in [("AUTH", auth), ("RANKINGS", Rankings(Path(testdir) / "board")), ("SECRET", "")]:
            stack.enter_context(patch.object(server, name, value))
        stack.enter_context(patch.object(auth, "exchange_code", return_value=("test-token", 120)))
        stack.enter_context(patch.object(auth, "fetch_user", return_value={"id": "42", "name": "测试读者"}))
        self.http = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)

    def request(self, path, method="GET", obj=None, cookie="", origin=""):
        conn = http.client.HTTPConnection(*self.http.server_address, timeout=4)
        try:
            headers = {"Cookie": cookie}
            if origin:
                headers["Origin"] = origin
            if obj is not None:
                headers["Content-Type"] = "application/json"
            conn.request(method, path, body=json.dumps(obj) if obj is not None else None, headers=headers)
            r = conn.getresponse()
            body = r.read()
            self.assertEqual(r.getheader("Cache-Control"), "no-store")
            return r, json.loads(body) if body else None
        finally:
            conn.close()

    def test_login_check_repeat_board_and_logout(self):
        start, _ = self.request("/auth/login")
        self.assertEqual(start.status, 303)
        state = parse_qs(urlsplit(start.getheader("Location")).query)["state"][0]
        nonce = start.getheader("Set-Cookie").split(";", 1)[0]
        callback, _ = self.request("/auth/callback?" + urlencode({"state": state, "authorization_code": "test-only"}), cookie=nonce)
        self.assertEqual(callback.getheader("Location"), "/chazheju/")
        cookies = SimpleCookie()
        for k, v in callback.getheaders():
            if k.lower() == "set-cookie":
                cookies.load(v)
        cookie = next(m.OutputString().split(";",1)[0] for m in cookies.values() if m.value)
        query = {"sentence": "2023年我国成年人平均读了4.75本纸质书。", "author_name": "不可采信的作者"}
        for expected in ("recorded", "duplicate"):
            _, result = self.request("/api/check", "POST", query, cookie, self.origin)
            self.assertEqual(result["tracking"], {"status": expected, "author_verified": False})
        _, me = self.request("/api/me", cookie=cookie)
        self.assertEqual(me["user"], {"name": "测试读者"})
        self.assertEqual(me["stats"]["supported"], 1)
        self.assertIn("第一次追问", me["stats"]["badges"])
        _, board = self.request("/api/rankings")
        self.assertEqual(board["authors"], [])
        self.assertEqual(board["readers"][0]["total"], 1)
        self.assertNotEqual(board["readers"][0]["name"], "测试读者")
        rejected, _ = self.request("/auth/logout", "POST", cookie=cookie, origin="https://unrelated.example")
        self.assertEqual(rejected.status, 403)
        self.request("/auth/logout", "POST", cookie=cookie, origin=self.origin)
        _, guest = self.request("/api/me", cookie=cookie)
        self.assertIsNone(guest["user"])
        _, result = self.request("/api/check", "POST", query)
        self.assertEqual(result["tracking"]["status"], "guest")
