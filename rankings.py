"""Persistent counts for signed-in checks. Identity and attribution come from the server."""

import hashlib
import hmac
import re
import sqlite3
import unicodedata
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class VerifiedSource:
    """Only construct after checking the selected text, work and author together."""

    kind: str
    content_id: str
    author_id: str
    author_name: str

    def key(self):
        if self.kind not in ("answer", "article") or not re.fullmatch(r"[0-9]{1,30}", self.content_id):
            raise ValueError("Unknown Zhihu work")
        if not self.author_id.strip() or not self.author_name.strip():
            raise ValueError("Missing verified author")
        return f"{self.kind}/{int(self.content_id)}"


def evidence_outcome(result):
    """Classify only unanimous claim judgments backed by the curated source collection."""
    kinds = set()
    for claim in result.get("claims", []):
        has_reference = any(source.get("channel") == "local" and source.get("url")
                            for source in claim.get("sources", []))
        kind = claim.get("kind")
        if not has_reference or kind not in ("supported", "contradicted"):
            return "unresolved"
        kinds.add(kind)
    return kinds.pop() if len(kinds) == 1 else "unresolved"


def normalized_sentence(text):
    # Normalise copy/paste variants while preserving case, words and internal punctuation.
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[\u200b\ufeff]", "", text)
    text = re.sub(r"\s+", " ", text).strip().rstrip("。.!?！？").rstrip()
    return re.sub(r"(?<=[\u3400-\u9fff0-9]) (?=[\u3400-\u9fff0-9])", "", text)


def summarize(name, rank, total, supported, contradicted):
    resolved = supported + contradicted
    return {"name": name, "rank": rank, "total": total,
            "supported": supported, "contradicted": contradicted,
            "unresolved": total - resolved, "resolved": resolved,
            "support_rate": round(100 * supported / resolved, 1) if resolved else None,
            "refute_rate": round(100 * contradicted / resolved, 1) if resolved else None}


def reader_badges(stats):
    badges = []
    if stats["total"] >= 1:
        badges.append("第一次追问")
    if stats["supported"] and stats["contradicted"]:
        badges.append("正反都有据")
    if stats["total"] >= 10:
        badges.append("十句求证")
    return badges


class Rankings:
    def __init__(self, db_path):
        self.path = Path(db_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS rank_config (
                    singleton INTEGER PRIMARY KEY CHECK(singleton = 1), salt BLOB NOT NULL
                );
                INSERT OR IGNORE INTO rank_config VALUES (1, randomblob(32));
                CREATE TABLE IF NOT EXISTS rank_authors (
                    author TEXT PRIMARY KEY, name TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS rank_works (
                    work TEXT PRIMARY KEY, author TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS rank_checks (
                    reader TEXT NOT NULL, work TEXT NOT NULL, phrase BLOB NOT NULL,
                    outcome TEXT NOT NULL CHECK(outcome IN ('supported','contradicted','unresolved')),
                    PRIMARY KEY(reader, work, phrase)
                ) WITHOUT ROWID;
                CREATE INDEX IF NOT EXISTS rank_checks_work ON rank_checks(work);
            """)
            self._salt = db.execute("SELECT salt FROM rank_config WHERE singleton = 1").fetchone()[0]

    def _digest(self, purpose, value):
        return hmac.new(self._salt, (purpose + "\0" + value).encode("utf-8"), hashlib.sha256)

    def record(self, user_id, sentence, result, source=None):
        """Return True for a new signed-in sample. A repeat refreshes its verdict in place."""
        if not user_id or result.get("status") not in ("local_evidence", "leads", "no_results", "partial"):
            return False
        normalized = normalized_sentence(sentence)
        if not normalized or not result.get("claims"):
            return False
        if source is not None and not isinstance(source, VerifiedSource):
            raise TypeError("A server-verified attribution is required")
        work = source.key() if source else ""
        reader = self._digest("reader", user_id).hexdigest()
        phrase = self._digest("phrase", normalized).digest()
        outcome = evidence_outcome(result)
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            if source:
                db.execute("""INSERT INTO rank_authors VALUES (?, ?) ON CONFLICT(author)
                              DO UPDATE SET name=excluded.name""", (source.author_id, source.author_name))
                db.execute("""INSERT INTO rank_works VALUES (?, ?) ON CONFLICT(work)
                              DO UPDATE SET author=excluded.author""", (work, source.author_id))
            inserted = db.execute("""INSERT INTO rank_checks VALUES (?, ?, ?, ?)
                                   ON CONFLICT(reader, work, phrase) DO NOTHING""",
                                  (reader, work, phrase, outcome))
            if inserted.rowcount:
                return True
            db.execute("""UPDATE rank_checks SET outcome=? WHERE reader=? AND work=? AND phrase=?
                          AND outcome <> ?""", (outcome, reader, work, phrase, outcome))
            return False

    def snapshot(self, user_id=None):
        """Read the top 20 of each board and the signed-in reader in one database snapshot."""
        viewer = self._digest("reader", user_id).hexdigest() if user_id else None
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            readers = db.execute("""
                WITH counts AS (
                    SELECT reader, count(*) AS total, sum(outcome='supported') AS supported,
                           sum(outcome='contradicted') AS contradicted FROM rank_checks GROUP BY reader
                ), ranked AS (
                    SELECT *, rank() OVER (ORDER BY total DESC) AS place,
                           row_number() OVER (ORDER BY total DESC, reader) AS position FROM counts
                ) SELECT * FROM ranked WHERE position <= 20 OR reader=? ORDER BY position
            """, (viewer,)).fetchall()
            authors = db.execute("""
                WITH counts AS (
                    SELECT a.author, a.name, count(*) AS total, count(DISTINCT c.work) AS works,
                           sum(c.outcome='supported') AS supported, sum(c.outcome='contradicted') AS contradicted
                    FROM rank_checks c JOIN rank_works w ON w.work=c.work JOIN rank_authors a ON a.author=w.author
                    GROUP BY a.author, a.name
                ) SELECT *, rank() OVER (ORDER BY total DESC) AS place FROM counts
                  ORDER BY total DESC, name, author LIMIT 20
            """).fetchall()

        def alias(reader):
            return "核查员 " + reader[:10].upper()

        me = summarize(alias(viewer), None, 0, 0, 0) if viewer else None
        reader_board = []
        for row in readers:
            stats = summarize(alias(row["reader"]), row["place"], row["total"], row["supported"],
                              row["contradicted"])
            if row["position"] <= 20:
                reader_board.append(stats)
            if row["reader"] == viewer:
                me = stats.copy()
        if me is not None:
            me["badges"] = reader_badges(me)
        author_board = []
        for row in authors:
            stats = summarize(row["name"], row["place"], row["total"], row["supported"], row["contradicted"])
            stats["works"] = row["works"]
            author_board.append(stats)
        return {"readers": reader_board, "authors": author_board, "me": me}
