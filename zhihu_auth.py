"""Zhihu's authorization-code flow. OAuth tokens are used once for /user.
Only short-lived application sessions and pending logins stay in memory.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import secrets
import threading
import time
from dataclasses import dataclass
from http.cookies import CookieError, SimpleCookie
from typing import Mapping
from urllib.parse import urlencode, urlsplit


OAUTH_HOST = "openapi.zhihu.com"
STATE_COOKIE = "chazheju_oauth_state"
MAX_PENDING_LOGINS = 4096
MAX_RESPONSE_BYTES = 512 * 1024
NONCE = re.compile(r"[A-Za-z0-9_-]{43}")


class AuthError(Exception):
    def __init__(self, status: str, message: str, http_code: int = 400):
        self.status = status
        self.http_code = http_code
        super().__init__(message)


@dataclass
class _Session:
    expires_at: float
    user: dict[str, str]


def _callback_home(uri: str) -> str:
    """A trusted, local path for both cookies and the post-login redirect."""
    if not uri or not uri.isascii() or re.search(r"[\x00-\x20\x7f\\]", uri):
        return ""
    try:
        parsed = urlsplit(uri)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError:
        return ""
    local_http = parsed.scheme == "http" and hostname in ("localhost", "127.0.0.1", "::1")
    if not hostname or not (parsed.scheme == "https" or local_http) or port == 0:
        return ""
    if parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment:
        return ""
    if not re.fullmatch(r"/(?:[\w.~-]+/)*auth/callback", parsed.path, flags=re.ASCII):
        return ""
    if any(segment in (".", "..") for segment in parsed.path.split("/")):
        return ""
    return parsed.path[:-len("auth/callback")]


def _cookie_value(header: str | None, name: str) -> str:
    cookies = SimpleCookie()
    try:
        cookies.load(header or "")
    except (CookieError, ValueError):
        return ""
    morsel = cookies.get(name)
    if morsel and NONCE.fullmatch(morsel.value):
        return morsel.value
    return ""


def _parameter(query: Mapping[str, object], name: str) -> str:
    value = query.get(name, "")
    if isinstance(value, (list, tuple)):
        if len(value) != 1:
            raise AuthError("invalid_callback", "登录回调参数有误，请重新发起登录。")
        value = value[0]
    if not isinstance(value, str):
        raise AuthError("invalid_callback", "登录回调参数有误，请重新发起登录。")
    return value


class ZhihuAuth:
    def __init__(self, *, app_id=None, app_key=None, redirect_uri=None, state_ttl=600,
                 session_ttl=3600, cookie_name="chazheju_session", secure_cookie=None,
                 clock=time.monotonic):
        self.app_id = (os.getenv("ZHIHU_OAUTH_APP_ID", "") if app_id is None else app_id).strip()
        self.app_key = (os.getenv("ZHIHU_OAUTH_APP_KEY", "") if app_key is None else app_key).strip()
        self.redirect_uri = os.getenv("ZHIHU_OAUTH_REDIRECT_URI", "") if redirect_uri is None else redirect_uri
        self.home_path = _callback_home(self.redirect_uri)
        self.secure_cookie = self.redirect_uri.startswith("https:") or secure_cookie is not False
        self.state_ttl = int(state_ttl)
        self.session_ttl = int(session_ttl)
        if min(self.state_ttl, self.session_ttl) < 1:
            raise ValueError("Login timeouts must be positive")
        self.cookie_name = cookie_name
        self._clock = clock
        self._lock = threading.Lock()
        self._states: dict[str, tuple[float, str]] = {}
        self._sessions: dict[str, _Session] = {}

    @property
    def configured(self) -> bool:
        return bool(self.app_id and self.app_key and self.home_path)

    def _require_configured(self):
        if not self.configured:
            raise AuthError("not_configured", "知乎登录的应用凭据或回调地址尚未配置。", 503)

    def _set_cookie(self, name, value, max_age):
        # Logout is harmless without configured credentials and sets no broad cookie.
        path = self.home_path or "/auth/"
        flags = f"; Path={path}; HttpOnly; SameSite=Lax; Max-Age={max_age}"
        return f"{name}={value}{flags}" + ("; Secure" if self.secure_cookie else "")

    def begin(self) -> tuple[str, str]:
        self._require_configured()
        state = secrets.token_urlsafe(32)
        browser_nonce = secrets.token_urlsafe(32)
        now = self._clock()
        with self._lock:
            self._states = {s: a for s, a in self._states.items() if a[0] > now}
            self._sessions = {k: s for k, s in self._sessions.items() if s.expires_at > now}
            if len(self._states) >= MAX_PENDING_LOGINS:
                raise AuthError("busy", "登录请求较多，请稍后重试。", 429)
            self._states[state] = (now + self.state_ttl, browser_nonce)
        params = urlencode({"redirect_uri": self.redirect_uri, "app_id": self.app_id,
                            "response_type": "code", "state": state})
        return f"https://{OAUTH_HOST}/authorize?{params}", self._set_cookie(STATE_COOKIE, browser_nonce, self.state_ttl)

    def complete(self, query: Mapping[str, object], cookie_header: str | None) -> tuple[dict, list[str]]:
        self._require_configured()
        state = _parameter(query, "state")
        browser_nonce = _cookie_value(cookie_header, STATE_COOKIE)
        if not NONCE.fullmatch(state) or not browser_nonce:
            raise AuthError("state_mismatch", "登录请求已失效，请重新点击知乎登录。")
        code = _parameter(query, "authorization_code")
        legacy_code = _parameter(query, "code")
        if "authorization_code" in query and "code" in query:
            raise AuthError("invalid_callback", "登录回调参数有误，请重新发起登录。")
        code = code or legacy_code
        with self._lock:
            attempt = self._states.get(state)
            if not attempt or attempt[0] <= self._clock():
                self._states.pop(state, None)
                raise AuthError("state_expired", "登录请求已过期，请重新点击知乎登录。")
            if not secrets.compare_digest(browser_nonce, attempt[1]):
                raise AuthError("state_mismatch", "请在发起登录的浏览器中重试。")
            del self._states[state]
        if not code:
            raise AuthError("missing_code", "知乎没有返回授权码，请重新点击知乎登录。")
        token, expires_in = self.exchange_code(code)
        expires_at = self._clock() + min(self.session_ttl, expires_in)
        user = self.fetch_user(token)
        del token
        remaining = expires_at - self._clock()
        if remaining <= 0:
            raise AuthError("session_expired", "知乎授权已过期，请重新登录。", 401)
        session_id = secrets.token_urlsafe(32)
        previous_session = _cookie_value(cookie_header, self.cookie_name)
        with self._lock:
            self._sessions.pop(previous_session, None)
            self._sessions[session_id] = _Session(expires_at, user)
        return dict(user), [self._set_cookie(self.cookie_name, session_id, max(1, int(remaining))),
                            self._set_cookie(STATE_COOKIE, "", 0)]

    def current_user(self, cookie_header: str | None) -> dict[str, str] | None:
        session_id = _cookie_value(cookie_header, self.cookie_name)
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                return None
            if session.expires_at <= self._clock():
                del self._sessions[session_id]
                return None
            return dict(session.user)

    def logout(self, cookie_header: str | None) -> str:
        session_id = _cookie_value(cookie_header, self.cookie_name)
        with self._lock:
            self._sessions.pop(session_id, None)
        return self._set_cookie(self.cookie_name, "", 0)

    def exchange_code(self, code: str) -> tuple[str, int]:
        body = urlencode({"app_id": self.app_id, "app_key": self.app_key, "grant_type": "authorization_code",
                          "redirect_uri": self.redirect_uri, "code": code}).encode("utf-8")
        data = self._request("POST", "/access_token", body, {"Content-Type": "application/x-www-form-urlencoded"})
        token = data.get("access_token")
        expires = str(data.get("expires_in", ""))
        if not isinstance(token, str) or not re.fullmatch(r"[!-~]{1,8192}", token):
            raise AuthError("token_exchange_failed", "知乎未签发有效的登录令牌，请重新登录。", 502)
        if not re.fullmatch(r"[1-9][0-9]{0,10}", expires):
            raise AuthError("token_exchange_failed", "知乎未返回有效的授权期限，请重新登录。", 502)
        return token, int(expires)

    def fetch_user(self, token: str) -> dict[str, str]:
        profile = self._request("GET", "/user", headers={"Authorization": "Bearer " + token})
        uid = str(profile.get("uid", ""))
        if not re.fullmatch(r"[1-9][0-9]{0,19}", uid):
            uid = profile.get("hash_id")
            if not isinstance(uid, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", uid):
                raise AuthError("profile_failed", "知乎没有返回可用的账号标识，请稍后重试。", 502)
            uid = "hash:" + uid
        name = profile.get("fullname")
        return {"id": uid, "name": name.strip()[:120] if isinstance(name, str) and name.strip() else "知乎用户"}

    def _request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPSConnection(OAUTH_HOST, timeout=12)
        try:
            conn.request(method, path, body=body, headers={"Accept": "application/json", **(headers or {})})
            response = conn.getresponse()
            if not 200 <= response.status < 300:
                raise ValueError("Bad upstream status")
            raw = response.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise ValueError("Oversized upstream response")
            payload = json.loads(raw)
            if not isinstance(payload, dict) or payload.get("code") not in (None, 0, 20000):
                raise ValueError("Bad upstream result")
            # The API can return fields directly or in a success data envelope.
            data = payload.get("data", payload)
            if not isinstance(data, dict):
                raise ValueError("Missing upstream object")
            return data
        except (ValueError, OSError, http.client.HTTPException, RecursionError):
            raise AuthError("upstream_error", "知乎登录暂时不可用，请稍后重试。", 502) from None
        finally:
            conn.close()
