"""SQLite storage. Each operation opens its own connection, so threads never share one."""

import json
import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .models import Approval, Article, Draft, NewRequest, Rejection, Request, Run, Status

SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    number      INTEGER PRIMARY KEY AUTOINCREMENT,
    sender      TEXT NOT NULL,
    subject     TEXT NOT NULL,
    body        TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'new',
    version     INTEGER NOT NULL DEFAULT 1,
    created_at  TEXT NOT NULL,
    draft       TEXT,
    run         TEXT,
    error       TEXT,
    decision    TEXT
);
CREATE INDEX IF NOT EXISTS requests_status ON requests (status);
CREATE TABLE IF NOT EXISTS outbox (
    request     INTEGER PRIMARY KEY REFERENCES requests (number),
    recipient   TEXT NOT NULL,
    subject     TEXT NOT NULL,
    body        TEXT NOT NULL,
    created_at  TEXT NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS articles USING fts5 (
    id UNINDEXED, title, team UNINDEXED, text, tokenize = 'porter unicode61 remove_diacritics 2'
);
CREATE VIRTUAL TABLE IF NOT EXISTS solved USING fts5 (
    subject, body, tokenize = 'porter unicode61 remove_diacritics 2'
);
"""

STOP_WORDS = frozenset(
    """a about after again all also am an and any are as at be because been but by can cannot could did do does
    for from get had has have hello help hi how i if in into is it its just me my need no not of on or our
    please since so some still thank thanks that the their them then there they this to up was we were what
    when where which who why will with would you your""".split()
)


class Conflict(Exception):
    """Someone else changed the request first, or it is not in a state that allows this."""


class NotFound(Exception):
    pass


def match_any(text: str) -> str:
    """Turns free text into an FTS5 query. Quoting each word keeps user input from being read as syntax."""
    words = [w for w in re.findall(r"\w+", text.lower()) if len(w) > 1 and w not in STOP_WORDS]
    return " OR ".join(f'"{w}"' for w in dict.fromkeys(words[:60]))


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path) -> None:
        self.path = path
        with self._connect() as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript(SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    # Requests

    @staticmethod
    def _number(request_id: str) -> int:
        if not re.fullmatch(r"R-\d{1,15}", request_id, re.ASCII):
            raise NotFound(request_id)
        return int(request_id[2:])

    @staticmethod
    def _request(row: sqlite3.Row) -> Request:
        data: dict[str, Any] = dict(row)
        for field in ("draft", "run", "decision"):
            data[field] = json.loads(data[field]) if data[field] else None
        return Request(id=f"R-{data.pop('number')}", **data)

    def add(self, new: NewRequest) -> Request:
        with self._connect() as db:
            cursor = db.execute(
                "INSERT INTO requests (sender, subject, body, created_at) VALUES (?, ?, ?, ?)",
                (new.sender, new.subject, new.body, now()),
            )
            number = cursor.lastrowid
        return self.get(f"R-{number}")

    def get(self, request_id: str) -> Request:
        with self._connect() as db:
            row = db.execute("SELECT * FROM requests WHERE number = ?", (self._number(request_id),)).fetchone()
        if row is None:
            raise NotFound(request_id)
        return self._request(row)

    def requests(self, limit: int = 200) -> list[Request]:
        with self._connect() as db:
            rows = db.execute("SELECT * FROM requests ORDER BY number DESC LIMIT ?", (limit,)).fetchall()
        return [self._request(row) for row in rows]

    def claim(self) -> Request | None:
        """Takes the oldest new request. One statement, so two workers can never take the same one."""
        with self._connect() as db:
            row = db.execute(
                """UPDATE requests SET status = 'drafting', version = version + 1
                   WHERE number = (SELECT number FROM requests WHERE status = 'new' ORDER BY number LIMIT 1)
                   RETURNING *"""
            ).fetchone()
        return self._request(row) if row else None

    def release_unfinished(self) -> None:
        """After a crash, work that was under way goes back to the queue."""
        with self._connect() as db:
            db.execute("UPDATE requests SET status = 'new' WHERE status = 'drafting'")

    def _move(
        self,
        db: sqlite3.Connection,
        request_id: str,
        version: int,
        allowed: tuple[Status, ...],
        **changes: Any,
    ) -> sqlite3.Row:
        """Changes a request only if nobody else did since `version` was read."""
        columns = ", ".join(f"{name} = :{name}" for name in changes)
        states = ", ".join(f"'{s}'" for s in allowed)
        row: sqlite3.Row | None = db.execute(
            f"""UPDATE requests SET {columns}, version = version + 1
                WHERE number = :number AND version = :version AND status IN ({states}) RETURNING *""",
            {**changes, "number": self._number(request_id), "version": version},
        ).fetchone()
        if row is None:
            raise Conflict("This request has changed in the meantime. Load it again.")
        return row

    def finish(self, request: Request, draft: Draft, run: Run) -> None:
        with self._connect() as db:
            self._move(
                db, request.id, request.version, (Status.DRAFTING,),
                status=Status.READY, draft=draft.model_dump_json(), run=run.model_dump_json(), error=None,
            )  # fmt: skip

    def fail(self, request: Request, error: str) -> None:
        with self._connect() as db:
            self._move(db, request.id, request.version, (Status.DRAFTING,), status=Status.FAILED, error=error)

    def retry(self, request_id: str, version: int) -> Request:
        with self._connect() as db:
            allowed = (Status.FAILED, Status.READY)
            return self._request(self._move(db, request_id, version, allowed, status=Status.NEW, error=None))

    def approve(self, request_id: str, approval: Approval) -> Request:
        """Records the decision and queues the reply together, so neither can happen without the other."""
        current = self.get(request_id)
        draft = current.draft
        decision = {
            **approval.model_dump(exclude={"version"}),
            "at": now(),
            "edited": draft is None
            or (approval.reply, approval.team, approval.priority) != (draft.reply.strip(), draft.team, draft.priority),
        }
        with self._connect() as db:
            row = self._move(
                db, request_id, approval.version, (Status.READY,),
                status=Status.APPROVED, decision=json.dumps(decision),
            )  # fmt: skip
            number = row["number"]
            db.execute(
                "INSERT INTO outbox VALUES (?, ?, ?, ?, ?)",
                (number, row["sender"], f"Re: {row['subject']} [R-{number}]", approval.reply, now()),
            )
            db.execute(
                "INSERT INTO solved (rowid, subject, body) VALUES (?, ?, ?)",
                (number, row["subject"], row["body"]),
            )
        return self._request(row)

    def reject(self, request_id: str, rejection: Rejection) -> Request:
        decision = json.dumps({"reason": rejection.reason, "at": now()})
        with self._connect() as db:
            allowed = (Status.READY, Status.FAILED)
            row = self._move(db, request_id, rejection.version, allowed, status=Status.MANUAL, decision=decision)
        return self._request(row)

    def outbox(self) -> list[dict[str, Any]]:
        with self._connect() as db:
            return [dict(row) for row in db.execute("SELECT * FROM outbox ORDER BY request")]

    def recent_from(self, sender: str, before: str, limit: int = 5) -> list[Request]:
        with self._connect() as db:
            rows = db.execute(
                """SELECT * FROM requests WHERE sender = ? COLLATE NOCASE AND number < ?
                   ORDER BY number DESC LIMIT ?""",
                (sender, self._number(before), limit),
            ).fetchall()
        return [self._request(row) for row in rows]

    def search_solved(self, text: str, limit: int = 3) -> list[Request]:
        query = match_any(text)
        if not query:
            return []
        with self._connect() as db:
            rows = db.execute(
                """SELECT requests.* FROM solved JOIN requests ON requests.number = solved.rowid
                   WHERE solved MATCH ? ORDER BY bm25(solved, 3, 1) LIMIT ?""",
                (query, limit),
            ).fetchall()
        return [self._request(row) for row in rows]

    # Knowledge

    def load_articles(self, folder: Path) -> int:
        """Replaces the whole index, so an article deleted from the folder is gone here too."""
        articles = [parse_article(path) for path in sorted(folder.glob("*.md"))]
        with self._connect() as db:
            db.execute("DELETE FROM articles")
            db.executemany(
                "INSERT INTO articles (id, title, team, text) VALUES (?, ?, ?, ?)",
                [(a.id, a.title, a.team, a.text) for a in articles],
            )
        return len(articles)

    def search_articles(self, text: str, limit: int = 4) -> list[Article]:
        query = match_any(text)
        if not query:
            return []
        with self._connect() as db:
            rows = db.execute(
                """SELECT id, title, team, text FROM articles WHERE articles MATCH ?
                   ORDER BY bm25(articles, 0, 4, 0, 1) LIMIT ?""",
                (query, limit),
            ).fetchall()
        return [Article(**dict(row)) for row in rows]

    def article(self, article_id: str) -> Article:
        with self._connect() as db:
            row = db.execute("SELECT id, title, team, text FROM articles WHERE id = ?", (article_id,)).fetchone()
        if row is None:
            raise NotFound(article_id)
        return Article(**dict(row))


def parse_article(path: Path) -> Article:
    title, _, rest = path.read_text(encoding="utf-8").partition("\n")
    team, _, text = rest.strip().partition("\n")
    if not title.startswith("# ") or not team.startswith("Team: "):
        raise ValueError(f"{path.name} must start with '# Title' and 'Team: name'")
    return Article(id=path.stem, title=title[2:].strip(), team=team.removeprefix("Team: ").strip(), text=text.strip())
