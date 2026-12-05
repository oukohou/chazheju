import json
import unittest
from unittest.mock import patch

from attribution import canonical_zhihu_url, verified_source


URL = "https://www.zhihu.com/question/12/answer/34"
TEXT = "2023 年我国成年人平均读了 4.75 本纸质书"


def page_for(kind="answer", content=None, uid="a8d923", **fields):
    work = {"id": 34, "type": kind, "question": {"id": 12},
            "content": content if content is not None else f"<p>调查结果公布了。{TEXT}。</p>",
            "author": {"id": uid, "name": "同一个笔名"}}
    work.update(fields)
    state = {"initialState": {"entities": {kind + "s": {"34": work}}}}
    return '<script id="js-initialData" type="application/json">' + json.dumps(state) + '</script>'


class AttributionTests(unittest.TestCase):
    def test_canonical_urls_only_contact_known_hosts(self):
        self.assertEqual(canonical_zhihu_url(URL + "?from=app#answer"), URL[8:])
        for url in ("http://www.zhihu.com/question/12/answer/34", "https://other.test/p/1",
                    "https://www.zhihu.com:444/question/12/answer/34",
                    "https://user@zhuanlan.zhihu.com/p/1", "https://www.zhihu.com/question/12"):
            with patch("attribution._fetch_page") as fetch:
                self.assertIsNone(verified_source({}, url, TEXT))
                fetch.assert_not_called()

    def test_answer_paragraph_and_same_name_authors(self):
        with patch("attribution._fetch_page", return_value=page_for()) as fetch:
            source = verified_source({}, URL, TEXT)
            fetch.assert_called_once_with("www.zhihu.com", "/question/12/answer/34")
            self.assertEqual((source.kind, source.content_id, source.author_id), ("answer", "34", "a8d923"))
        with patch("attribution._fetch_page", return_value=page_for(kind="article", uid="be412d")):
            second = verified_source({}, "https://zhuanlan.zhihu.com/p/34", TEXT + "。")
            self.assertEqual(second.author_name, source.author_name)
            self.assertNotEqual(second.author_id, source.author_id)

    def test_boundaries_skip_negation_quotes_and_questions(self):
        for content in (f"<p>我不同意{TEXT}。</p>", f"<p>有人误称：{TEXT}。</p>",
                        f"<blockquote>{TEXT}。</blockquote>", f"<p>有人说：“看看。{TEXT}。”</p>",
                        f"<p>{TEXT}吗？</p>", f"<p>{TEXT}？</p>",
                        f"<p>{TEXT}的说法有误。</p>", f"<p>有人说并非<br>{TEXT}。</p>"):
            with self.subTest(content=content), patch("attribution._fetch_page", return_value=page_for(content=content)):
                self.assertIsNone(verified_source({}, URL, TEXT))

    def test_wrong_entity_id_or_anonymous_authorship(self):
        for updates in ({"question": {"id": 99}}, {"id": 35}, {"type": "article"}, {"isAnonymous": True},
                        {"author": {"name": "仅有昵称"}}, {"author": {"id": "0", "name": "匿名用户"}},
                        {"author": {"id": "928f", "name": "匿名用户"}}, {"content": "<p>原文是另一件事。</p>"}):
            with self.subTest(updates=updates), patch("attribution._fetch_page", return_value=page_for(**updates)):
                self.assertIsNone(verified_source({}, URL, TEXT))

    def test_search_snippets_never_substitute_for_public_page(self):
        result = {"sources": [{"url": URL, "snippet": TEXT, "author_id": "someone", "author_name": "someone"}]}
        for html in (None, '<html>登录或验证</html>', '<script id="js-initialData">{}</script>'):
            with patch("attribution._fetch_page", return_value=html):
                self.assertIsNone(verified_source(result, URL, TEXT))
        with patch("attribution._fetch_page", side_effect=TimeoutError):
            self.assertIsNone(verified_source(result, URL, TEXT))


if __name__ == "__main__":
    unittest.main()
