"""Protocol, session isolation and lifetime checks, without contacting Zhihu."""

from concurrent.futures import ThreadPoolExecutor
import json
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from zhihu_auth import AuthError, ZhihuAuth


CALLBACK = "https://example.test/chazheju/auth/callback"
USER = {"id": "969570047710216200", "name": "查证者"}


class ZhihuAuthTests(unittest.TestCase):
    def setUp(self):
        self.now = 1000
        self.auth = ZhihuAuth(app_id="app", app_key="test-only", redirect_uri=CALLBACK, clock=lambda: self.now)
        self.exchange = self.enter_patch("exchange_code", ("test-access-token", 100))
        self.profile = self.enter_patch("fetch_user", USER.copy())

    def enter_patch(self, name, value):
        patcher = patch.object(self.auth, name, return_value=value)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def begin(self):
        url, set_cookie = self.auth.begin()
        return parse_qs(urlsplit(url).query)["state"][0], set_cookie.split(";", 1)[0]

    def finish(self, state, cookie):
        return self.auth.complete({"authorization_code": ["test-code"], "state": [state]}, cookie)

    def test_public_authorize_contract_and_path_scoped_cookies(self):
        url, set_cookie = self.auth.begin()
        parsed = urlsplit(url)
        self.assertEqual(parsed.scheme + "://" + parsed.netloc + parsed.path, "https://openapi.zhihu.com/authorize")
        query = parse_qs(parsed.query)
        state = query.pop("state")[0]
        self.assertEqual(query, {"app_id": ["app"], "redirect_uri": [CALLBACK], "response_type": ["code"]})
        self.assertNotIn(state, set_cookie)
        self.assertEqual(self.auth.home_path, "/chazheju/")
        user, headers = self.finish(state, set_cookie.split(";", 1)[0])
        self.assertEqual(user, USER)
        for cookie in [set_cookie, *headers]:
            self.assertIn("Path=/chazheju/;", cookie)
            self.assertIn("HttpOnly", cookie)
            self.assertIn("SameSite=Lax", cookie)
            self.assertIn("Secure", cookie)
        self.assertEqual(self.auth.current_user(headers[0].split(";", 1)[0]), USER)
        self.assertNotIn("test-access-token", repr(self.auth._sessions))
        self.assertNotIn("test-access-token", repr(headers))

    def test_rejects_unsafe_or_unhandled_callback_paths(self):
        for uri in ("", "garbage", "//example.test/auth/callback", "http://example.test/auth/callback",
                    "https://example.test//other.test/auth/callback", "https://example.test/x/../auth/callback",
                    "https://example.test/x/%2f/auth/callback", "https://example.test/project/auth/wrong",
                    "https://u:pw@example.test/auth/callback", CALLBACK + "?url=1", CALLBACK + "#frag"):
            with self.subTest(uri=uri):
                config = ZhihuAuth(app_id="app", app_key="key", redirect_uri=uri)
                self.assertFalse(config.configured)
                with self.assertRaises(AuthError) as err:
                    config.begin()
                self.assertEqual(err.exception.http_code, 503)
        self.assertEqual(ZhihuAuth(redirect_uri="https://example.test/auth/callback").home_path, "/")

    def test_wrong_browser_cannot_consume_another_browsers_state(self):
        first, browser_a = self.begin()
        _, browser_b = self.begin()
        with self.assertRaises(AuthError):
            self.finish(first, browser_b)
        self.exchange.assert_not_called()
        self.finish(first, browser_a)
        self.exchange.assert_called_once()

    def test_bad_parameters_cannot_reach_exchange(self):
        state, cookie = self.begin()
        queries = [{"state": [state, state], "code": ["test"]},
                   {"state": [state], "code": ["a", "b"]},
                   {"state": [state], "authorization_code": ["a"], "code": ["b"]},
                   {"state": ["非ASCII"], "code": ["x"]},
                   {"state": [state], "error": ["access_denied"]}]
        for query in queries:
            with self.subTest(query=query), self.assertRaises(AuthError):
                self.auth.complete(query, cookie)
        self.exchange.assert_not_called()

    def test_concurrent_callbacks_consume_state_once(self):
        state, cookie = self.begin()

        def submit(_):
            try:
                self.finish(state, cookie)
                return True
            except AuthError:
                return False

        with ThreadPoolExecutor(max_workers=4) as executor:
            self.assertEqual(sum(executor.map(submit, range(4))), 1)
        self.exchange.assert_called_once()

    def test_pending_attempt_limit_and_expiry(self):
        with patch("zhihu_auth.MAX_PENDING_LOGINS", 2):
            state, cookie = self.begin()
            self.begin()
            with self.assertRaises(AuthError) as err:
                self.begin()
            self.assertEqual(err.exception.http_code, 429)
            self.now += self.auth.state_ttl
            with self.assertRaises(AuthError):
                self.finish(state, cookie)
            self.begin()

    def test_cookie_expires_by_both_provider_and_local_cap(self):
        for provider, local, expected in ((2, 3600, 2), (300, 4, 4)):
            with self.subTest(provider=provider):
                self.auth.session_ttl = local
                self.exchange.return_value = ("token", provider)
                _, headers = self.finish(*self.begin())
                session = headers[0].split(";", 1)[0]
                self.assertIn(f"Max-Age={expected};", headers[0])
                self.now += expected
                self.assertIsNone(self.auth.current_user(session))
        self.exchange.return_value = ("token", 2)
        self.profile.side_effect = lambda token: self._delayed_profile()
        with self.assertRaises(AuthError):
            self.finish(*self.begin())

    def _delayed_profile(self):
        self.now += 3
        return USER

    def test_logout_invalidates_server_session(self):
        _, headers = self.finish(*self.begin())
        session = headers[0].split(";", 1)[0]
        self.assertIn("Max-Age=0", self.auth.logout(session))
        self.assertIsNone(self.auth.current_user(session))

    def test_documented_exchange_and_profile_wire_formats(self):
        auth = ZhihuAuth(app_id="app", app_key="test-only", redirect_uri=CALLBACK)
        for uid in (969570047710216200, "969570047710216200"):
            token_response = {"code": 20000, "data": {"access_token": "test", "expires_in": "30"}}
            profile_response = {"code": 20000, "data": {"uid": uid, "fullname": "查证者", "phone_no": "unused"}}
            with patch("zhihu_auth.http.client.HTTPSConnection") as https:
                conn = https.return_value
                conn.getresponse.return_value.status = 200
                conn.getresponse.return_value.read.side_effect = [json.dumps(r).encode() for r in (token_response, profile_response)]
                token, expires = auth.exchange_code("test-code")
                self.assertEqual(expires, 30)
                self.assertEqual(auth.fetch_user(token), USER)
                token_call, profile_call = conn.request.call_args_list
                self.assertEqual(token_call.args, ("POST", "/access_token"))
                self.assertEqual(parse_qs(token_call.kwargs["body"].decode()), {
                    "app_id": ["app"], "app_key": ["test-only"], "grant_type": ["authorization_code"],
                    "redirect_uri": [CALLBACK], "code": ["test-code"]})
                self.assertEqual(profile_call.args, ("GET", "/user"))
                self.assertEqual(profile_call.kwargs["headers"]["Authorization"], "Bearer test")

    def test_malformed_or_expired_provider_lifetime_is_rejected(self):
        auth = ZhihuAuth(app_id="app", app_key="test-only", redirect_uri=CALLBACK)
        for value in (None, 0, -1, "0", True, "bad", 1.5):
            with self.subTest(value=value), patch.object(auth, "_request", return_value={
                        "access_token": "token", "expires_in": value}), self.assertRaises(AuthError):
                auth.exchange_code("code")


if __name__ == "__main__":
    unittest.main()
