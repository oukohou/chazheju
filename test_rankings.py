import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from evidence import local_lookup
from rankings import Rankings, VerifiedSource, evidence_outcome


class RankingTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "ranks.sqlite3"
        self.board = Rankings(self.path)
        self.sentence = "2023年我国成年人平均读了4.75本纸质书"
        self.proof = local_lookup([self.sentence])
        self.false_sentence = "2023年我国成年人平均读了94本纸质书"
        self.contrary = local_lookup([self.false_sentence])
        self.unknown = local_lookup(["这项新研究有多可信"])
        self.source = VerifiedSource("answer", "97", "author-42", "答主甲")

    def test_unresolved_evidence_is_separate_from_negative_results(self):
        self.assertEqual(evidence_outcome(self.proof), "supported")
        self.assertEqual(evidence_outcome(self.contrary), "contradicted")
        self.assertEqual(evidence_outcome(self.unknown), "unresolved")
        mixed = local_lookup([self.sentence, self.false_sentence])
        self.assertEqual(evidence_outcome(mixed), "unresolved")
        summarized = {"kind": "contradicted", "sources": [{"channel": "web", "url": "https://example.org"}]}
        self.assertEqual(evidence_outcome({"claims": [summarized]}), "unresolved")
        self.assertEqual(evidence_outcome({"verdict": {"title": "整句成立"}}), "unresolved")

    def test_guest_errors_and_unattributed_paste(self):
        self.assertFalse(self.board.record(None, self.sentence, self.proof))
        self.assertFalse(self.board.record("reader", self.sentence, {"status": "busy"}))
        self.assertEqual(self.board.snapshot(), {"readers": [], "authors": [], "me": None})
        with self.assertRaises(TypeError):
            self.board.record("reader", self.sentence, self.proof, {"author_name": "答主甲"})
        self.assertTrue(self.board.record("reader", "陌生的话", self.unknown))
        summary = self.board.snapshot("reader")
        self.assertEqual(summary["authors"], [])
        self.assertIsNone(summary["me"]["refute_rate"])
        self.assertEqual(summary["me"]["unresolved"], 1)
        self.assertEqual(summary["me"]["badges"], ["第一次追问"])

    def test_alias_count_and_verdict_survive_restart(self):
        private_id = "private-zhihu-account-example"
        self.assertTrue(self.board.record(private_id, self.sentence, self.proof, self.source))
        restarted = Rankings(self.path)
        self.assertTrue(restarted.record(private_id, self.false_sentence, self.contrary, self.source))
        self.assertTrue(restarted.record(private_id, "待核实的说法", self.unknown, self.source))
        result = restarted.snapshot(private_id)
        me, author = result["me"], result["authors"][0]
        self.assertEqual(me["name"], self.board.snapshot()["readers"][0]["name"])
        self.assertEqual((me["total"], me["resolved"], me["unresolved"]), (3, 2, 1))
        self.assertEqual((me["support_rate"], me["refute_rate"]), (50.0, 50.0))
        self.assertIn("正反都有据", me["badges"])
        self.assertEqual((author["total"], author["works"], author["name"]), (3, 1, "答主甲"))
        public_json = json.dumps(result, ensure_ascii=False)
        self.assertNotIn(private_id, public_json)
        self.assertNotIn(self.sentence, public_json)
        for text in (private_id, self.sentence):
            self.assertNotIn(text.encode(), self.path.read_bytes())

    def test_simultaneous_retries_and_revised_findings(self):
        variants = [self.sentence, "2023 年我国成年人平均读了 ４.７５ 本纸质书。"] * 4
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda text: self.board.record("r1", text, self.unknown, self.source), variants))
        self.assertEqual(sum(results), 1)
        renamed = VerifiedSource("answer", "00097", self.source.author_id, "新笔名")
        self.assertFalse(self.board.record("r1", self.sentence, self.proof, renamed))
        self.assertTrue(self.board.record("r2", self.sentence, self.proof, renamed))
        second = VerifiedSource("article", "97", self.source.author_id, "新笔名")
        self.assertTrue(self.board.record("r1", self.sentence, self.proof, second))
        self.assertTrue(self.board.record("r1", self.sentence, self.proof))
        snapshot = self.board.snapshot("r1")
        author = snapshot["authors"][0]
        self.assertEqual((author["total"], author["supported"], author["works"], author["name"]),
                         (3, 3, 2, "新笔名"))
        self.assertEqual((snapshot["me"]["total"], snapshot["me"]["rank"]), (3, 1))

    def test_personal_rank_outside_public_top_twenty(self):
        for person in range(20):
            for check in range(2):
                self.board.record(str(person), f"问题 {check}", self.unknown)
        self.board.record("other", "一条", self.unknown)
        result = self.board.snapshot("other")
        self.assertEqual(len(result["readers"]), 20)
        self.assertEqual({row["rank"] for row in result["readers"]}, {1})
        self.assertEqual(result["me"]["rank"], 21)
        self.assertIsNone(self.board.snapshot("new")["me"]["rank"])


if __name__ == "__main__":
    unittest.main()
