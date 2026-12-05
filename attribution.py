"""Attribute a selected sentence using the identified work on its public Zhihu page."""

import http.client
import json
import re
import threading
import time
from html.parser import HTMLParser
from urllib.parse import urlsplit

from rankings import VerifiedSource


PAGES = {
    "www.zhihu.com": re.compile(r"/question/([1-9][0-9]{0,24})/answer/([1-9][0-9]{0,24})"),
    "zhuanlan.zhihu.com": re.compile(r"/p/([1-9][0-9]{0,24})"),
}
MAX_PAGE = 2 * 1024 * 1024
PAGE_SLOTS = threading.BoundedSemaphore(4)


def canonical_zhihu_url(value):
    if not isinstance(value, str) or len(value) > 2048:
        return None
    try:
        url = urlsplit(value.strip())
    except ValueError:
        return None
    host = url.netloc.lower()
    path = url.path.rstrip("/")
    if url.scheme == "https" and host in PAGES and PAGES[host].fullmatch(path):
        return host + path
    return None


def _fetch_page(host, path):
    # Public GET only. Redirects (including sign-in and verification pages) end the lookup.
    conn = http.client.HTTPSConnection(host, timeout=3)
    deadline = time.monotonic() + 4
    try:
        conn.request("GET", path, headers={"Accept": "text/html", "User-Agent": "Chazheju/1.0"})
        response = conn.getresponse()
        if response.status != 200 or response.getheader("Content-Type", "").split(";")[0] != "text/html":
            return None
        if response.getheader("Content-Encoding", "identity") != "identity":
            return None
        length = response.getheader("Content-Length")
        if length and int(length) > MAX_PAGE:
            return None
        data = bytearray()
        while len(data) <= MAX_PAGE and time.monotonic() < deadline:
            chunk = response.read1(min(65536, MAX_PAGE + 1 - len(data)))
            if not chunk:
                return data.decode("utf-8")
            data.extend(chunk)
        return None
    finally:
        conn.close()


class _InitialState(HTMLParser):
    def __init__(self):
        super().__init__()
        self.active = False
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self.active = dict(attrs).get("id") == "js-initialData"

    def handle_endtag(self, tag):
        if tag == "script":
            self.active = False

    def handle_data(self, data):
        if self.active:
            self.parts.append(data)


class _Prose(HTMLParser):
    # Text in an embedded quotation belongs to its quoted source.
    excluded = {"blockquote", "q", "code", "pre", "script", "style", "figure", "del", "s"}
    blocks = {"p", "div", "li", "section", "h1", "h2", "h3", "h4", "h5", "h6"}

    def __init__(self):
        super().__init__()
        self.parts = []
        self.skipped = []

    def handle_starttag(self, tag, attrs):
        if tag in self.excluded:
            self.skipped.append(tag)
            self.parts.append("\ufffc")
        elif not self.skipped:
            if tag in self.blocks:
                self.parts.append("\n")
            elif tag == "br":
                self.parts.append(" ")

    def handle_endtag(self, tag):
        if self.skipped:
            if tag == self.skipped[-1]:
                self.skipped.pop()
        elif tag in self.blocks:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skipped:
            self.parts.append(" ".join(re.split(r"[\r\n]+", data)))


def _has_statement(content, selection):
    prose = _Prose()
    prose.feed(content)
    prose.close()
    # Refuse partial clauses (including a substring inside a negation), quoted speech
    # and questions. Formatting whitespace and an unselected final period may differ.
    target = " ".join(selection.split()).rstrip("。.")
    if not target:
        return False
    text = "".join(prose.parts)
    text = re.sub(r'“[^”]*(?:”|$)|「[^」]*(?:」|$)|『[^』]*(?:』|$)|"[^"]*(?:"|$)', "\ufffc", text)
    for part in re.split(r"\n+|(?<=[。！？!?])|(?<=\.)\s+(?=\S)", text):
        if target == " ".join(part.split()).rstrip("。.") and not part.rstrip().endswith(("?", "？")):
            return True
    return False


def verified_source(result, source_url, sentence):
    canonical = canonical_zhihu_url(source_url)
    if not canonical or not isinstance(sentence, str) or not sentence.strip():
        return None
    if not PAGE_SLOTS.acquire(blocking=False):
        return None
    try:
        host, _, path = canonical.partition("/")
        page = _fetch_page(host, "/" + path)
        if not page:
            return None
        initial = _InitialState()
        initial.feed(page)
        initial.close()
        entities = json.loads("".join(initial.parts))["initialState"]["entities"]
        ids = PAGES[host].fullmatch("/" + path).groups()
        kind = "answer" if len(ids) == 2 else "article"
        content_id = ids[-1]
        work = entities[kind + "s"][content_id]
        if str(work["id"]) != content_id or work.get("type", kind) != kind:
            return None
        if kind == "answer":
            question = work["question"]
            question_id = question["id"] if isinstance(question, dict) else question
            if str(question_id) != ids[0]:
                return None
        author = work["author"]
        # Normalised page state can hold an exact reference rather than a nested user.
        if isinstance(author, str):
            linked = entities["users"][author]
            if linked["id"] != author:
                return None
            author = linked
        if work.get("isAnonymous") or work.get("is_anonymous") or author.get("isAnonymous") or author.get("is_anonymous"):
            return None
        uid, name = author["id"], author["name"].strip()
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", uid) or uid.lower() in {"-1", "anonymous", "null"} or not uid.strip("0"):
            return None
        if not name or len(name) > 100 or name in {"匿名用户", "知乎用户", "已注销", "已注销用户"}:
            return None
        if not _has_statement(work["content"], sentence):
            return None
        return VerifiedSource(kind, content_id, uid, name)
    except (OSError, http.client.HTTPException, KeyError, ValueError, TypeError, AttributeError, RecursionError):
        return None
    finally:
        PAGE_SLOTS.release()
