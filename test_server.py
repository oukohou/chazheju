"""Contract and evidence regression tests; outbound calls are simulated."""

import json
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import server


SENTENCE = "近年来，我国居民银行存款持续走高，总量达到170万亿元，与此同时，社会消费品零售总额增速却有所回落。"
ITEM = {"Url": "https://example.org/report", "Title": "资料",
        "ContentText": "全国<em>住户存款</em>数据按月末余额统计。"}


class SearchTests(unittest.TestCase):
    def test_documented_wire_format(self):
        query = "数字 & 口径"
        with patch.object(server, "SECRET", "test-only"), patch.object(
                server.http.client, "HTTPSConnection") as https:
            connection = https.return_value
            reply = connection.getresponse.return_value
            reply.status = 200
            reply.read.return_value = json.dumps({"Code": 0, "Data": {"Items": [ITEM]}}).encode()
            for channel, path in (("web", "global_search"), ("zhihu", "zhihu_search")):
                with self.subTest(channel=channel):
                    source, = server.search(channel, query)
                    self.assertEqual(source["channel"], channel)
                    self.assertEqual(source["snippet"], "全国住户存款数据按月末余额统计。")
                    https.assert_called_with("developer.zhihu.com", timeout=9)
                    args, kwargs = connection.request.call_args
                    self.assertEqual(args[0], "GET")
                    url = urlsplit(args[1])
                    self.assertEqual(url.path, "/api/v1/content/" + path)
                    self.assertEqual(parse_qs(url.query), {"Query": [query], "Count": ["4"]})
                    self.assertEqual(kwargs["headers"]["Authorization"], "Bearer test-only")
                    self.assertLess(abs(int(kwargs["headers"]["X-Request-Timestamp"]) - server.time.time()), 5)

    def test_error_codes(self):
        for code, status in ((20001, "unauthorized"), (30001, "limited"), (99999, "upstream_error")):
            with self.subTest(code=code), patch.object(server, "upstream", return_value={"Code": code}):
                with self.assertRaises(server.CheckError) as exc:
                    server.search("web", "测试")
                self.assertEqual(exc.exception.status, status)

    def test_without_secret(self):
        with patch.object(server, "SECRET", ""), patch.object(server, "upstream") as upstream:
            result = server.run_check(SENTENCE, b"client")
            self.assertEqual(result["status"], "local_evidence")
            self.assertEqual(len(result["claims"]), 2)
            self.assertIn("175.2979", result["claims"][0]["note"])
            self.assertIn("3.4 个百分点", result["claims"][1]["note"])
            self.assertIn("整句仍缺证据", result["verdict"]["title"])
            self.assertIn("持续走势证据不足", result["verdict"]["reason"])
            self.assertIn("4.5% 降至", result["verdict"]["reason"])
            self.assertEqual({s["channel"] for s in result["sources"]}, {"local"})
            self.assertFalse(server.run_check("一个独特的未知事物", b"client")["sources"])
            upstream.assert_not_called()

    def test_local_verdicts(self):
        cases = [
            ("2026 年 9 月末，我国住户存款余额超过 170 万亿元。", "170 万亿元”成立", "175.2979"),
            ("2026 年 9 月末，我国住户存款余额超过 190 万亿元。", "190 万亿元”不成立", "175.2979"),
            ("我国住户存款超过190万亿元。", "若指 2026 年 9 月末", "不满足"),
            ("2026 年 9 月末我国住户存款为175.30万亿元。", "成立", "四舍五入"),
            ("2026年10月末我国住户存款超过190万亿元。", "证据不足", "9 月末"),
            ("2026年9月末上海住户存款超过170万亿元。", "证据不足", "全国"),
            ("2026年9月末我国住户存款超过170万亿元，同比增长9%。", "同比表述不符", "6.9%"),
            ("2025年和2026年前三季度，全国社零同比增速回落。", "回落成立", "3.4 个百分点"),
            ("2026年前十个月，全国社会消费品零售总额同比增长1.0%。", "相符", "416,464"),
            ("2026 年 1—9 月，全国社会消费品零售总额为 370,001 亿元，同比增长 1.1%。", "总额相符，社零同比增速相符", "370,001"),
            ("2026年1—9月社零总额为37.0001万亿元，同比下降1.1%。", "总额相符，社零同比增速不符", "同比增长 1.1%"),
            ("2025年前三季度全国社零总额为4亿元。", "证据不足", "4.5%"),
            ("2025年和2026年全年社零增速回落。", "证据不足", "前三季度"),
            ("2023 年我国成年人平均读了 4.75 本纸质书。", "阅读量成立", "4.75 本"),
            ("把纸书和电子书都算上，2023 年我国成年人平均只读了 4.75 本书。", "阅读量不成立", "8.15 本"),
            ("2023年我国小学生平均读了4.75本纸质书。", "证据不足", "成年国民"),
            ("2023年我国成年国民每天进行手机阅读。", "证据不足", "78.3%"),
            ("一个独特的未知事物", "证据不足", "没有能核对"),
        ]
        with patch.object(server, "SECRET", ""):
            for sentence, title, reason in cases:
                with self.subTest(sentence=sentence):
                    verdict = server.run_check(sentence, b"client")["verdict"]
                    self.assertIn(title, verdict["title"])
                    self.assertIn(reason, verdict["reason"])

    def simulated_check(self, responses, sentence=SENTENCE, model=False):
        with patch.object(server, "SECRET", "test-only"), patch.object(server, "reserve_budget"), patch.object(
                server, "check_rate"), patch.object(server, "ZHIDA_ENABLED", model), patch.object(
                server, "search", side_effect=responses):
            return server.run_check(sentence, b"client")

    def test_mixed_sources(self):
        result = self.simulated_check(lambda channel, query: server.clean_sources([ITEM], channel))
        self.assertEqual(result["status"], "leads")
        self.assertEqual(result["verdict"], server.local_lookup(server.split_claims(SENTENCE))["verdict"])
        for row in result["claims"]:
            self.assertEqual({s["channel"] for s in row["sources"]}, {"local", "zhihu", "web"})
            self.assertIn("本站收录", row["note"])

    def test_empty_search_with_and_without_curated_evidence(self):
        result = self.simulated_check(lambda channel, query: [])
        self.assertIn("联网检索未返回", result["summary"])
        self.assertEqual({row["status"] for row in result["claims"]}, {"local_evidence"})
        self.assertEqual({s["channel"] for s in result["sources"]}, {"local"})
        unknown = self.simulated_check(lambda channel, query: [], "一个独特的未知事物")
        self.assertEqual(unknown["status"], "no_results")
        self.assertIn("证据不足", unknown["verdict"]["title"])

    def test_partial_upstream_failure_keeps_other_channel(self):
        def one_channel(channel, query):
            if channel == "web":
                raise server.CheckError("limited", "检索受限", 429)
            return server.clean_sources([ITEM], channel)
        result = self.simulated_check(one_channel)
        self.assertEqual(result["status"], "partial")
        self.assertTrue(result["warnings"])
        self.assertEqual({s["channel"] for s in result["sources"]}, {"local", "zhihu"})
        self.assertEqual(result["verdict"], server.local_lookup(server.split_claims(SENTENCE))["verdict"])

    def test_remote_result_attributes_the_interpretation_to_its_verified_excerpt(self):
        quote = "住户存款数据按月末余额统计"
        point = {"source": 1, "quote": quote, "note": "摘要描述的是月末余额，不支持把它当作全月新增存款。"}
        reply = {"choices": [{"message": {"content": json.dumps({"points": [point]})}}]}
        with patch.object(server, "upstream", return_value=reply):
            result = self.simulated_check(lambda channel, query: server.clean_sources([ITEM], channel),
                                          "月末余额就是全月新增存款。", model=True)
        self.assertEqual(result["assessment"]["excerpts"], [{"url": ITEM["Url"], "quote": quote, "note": point["note"]}])
        self.assertEqual(result["verdict"]["title"], "有摘要可对照，待核对原文")
        self.assertTrue(result["verdict"]["reason"].startswith("按检索摘要"))
        self.assertIn(point["note"], result["verdict"]["reason"])
        self.assertIn("摘要摘录：“" + quote + "”", result["verdict"]["reason"])
        with patch.object(server, "upstream", return_value=reply):
            compound = self.simulated_check(lambda channel, query: server.clean_sources([ITEM], channel),
                                            "月末余额就是全月新增存款。同时就业人数在增长。", model=True)
        self.assertIn("证据不足", compound["verdict"]["title"])
        self.assertNotIn(point["note"], compound["verdict"]["reason"])

    def test_unrelated_title_does_not_confirm_a_claim(self):
        result = self.simulated_check(lambda channel, query: server.clean_sources(
            [dict(ITEM, ContentText="")], channel), "有人提出新的预测。")
        self.assertIn("证据不足", result["verdict"]["title"])
        self.assertIn("相关标题", result["verdict"]["reason"])

    def test_all_upstreams_fail(self):
        with self.assertRaises(server.CheckError) as exc:
            self.simulated_check(server.CheckError("unauthorized", "鉴权失败", 503))
        self.assertEqual(exc.exception.status, "unauthorized")

    def test_model_quote_must_exist_in_returned_snippet(self):
        sources = server.clean_sources([ITEM], "web")
        for quote, accepted in (("住户存款数据按月末余额统计", True), ("完全没有出现在原资料中的话", False)):
            point = {"source": 1, "quote": quote, "note": "统计的是期末余额。"}
            reply = {"choices": [{"message": {"content": json.dumps({"points": [point]})}}]}
            with self.subTest(accepted=accepted), patch.object(server, "reserve_budget"), patch.object(
                    server, "upstream", return_value=reply) as upstream:
                result = server.interpret("查一句", sources)
                method, path, raw = upstream.call_args.args
                self.assertEqual((method, path), ("POST", "/v1/chat/completions"))
                request = json.loads(raw)
                self.assertEqual(request["model"], "zhida-fast-1p5")
                self.assertFalse(request["stream"])
                self.assertIn('"points"', request["messages"][-1]["content"])
                self.assertIn(sources[0]["snippet"], request["messages"][-1]["content"])
                if accepted:
                    self.assertEqual(result["sources"], sources)
                    self.assertIn(quote, result["text"])
                else:
                    self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()
