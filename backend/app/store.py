from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS clicks (
    book_id INTEGER PRIMARY KEY,
    n       INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS searches (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    ts        REAL NOT NULL,
    kind      TEXT NOT NULL,
    query     TEXT NOT NULL,
    n_results INTEGER NOT NULL,
    took_ms   REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS searches_ts ON searches(ts);
"""


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._lock = threading.Lock()
        with self._conn() as c:
            # en mode par défaut chaque recherche enregistrée attendait un fsync, ça plombait le test de charge
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript(_SCHEMA)

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path, timeout=10)
        # avec le WAL, NORMAL ne synchronise plus qu'aux checkpoints
        c.execute("PRAGMA synchronous=NORMAL")
        return c

    def add_click(self, book_id: int) -> int:
        with self._lock, self._conn() as c:
            c.execute("INSERT INTO clicks(book_id, n) VALUES (?, 1) "
                      "ON CONFLICT(book_id) DO UPDATE SET n = n + 1", (book_id,))
            return c.execute("SELECT n FROM clicks WHERE book_id = ?", (book_id,)).fetchone()[0]

    def clicks_for(self, book_ids: list[int]) -> dict[int, int]:
        if not book_ids:
            return {}
        q = ",".join("?" * len(book_ids))
        with self._conn() as c:
            return dict(c.execute(f"SELECT book_id, n FROM clicks WHERE book_id IN ({q})", book_ids))

    def top_clicked(self, limit: int) -> list[tuple[int, int]]:
        with self._conn() as c:
            return c.execute("SELECT book_id, n FROM clicks ORDER BY n DESC, book_id LIMIT ?",
                             (limit,)).fetchall()

    def log_search(self, kind: str, query: str, n_results: int, took_ms: float) -> None:
        with self._lock, self._conn() as c:
            c.execute("INSERT INTO searches(ts, kind, query, n_results, took_ms) VALUES (?,?,?,?,?)",
                      (time.time(), kind, query[:200], n_results, took_ms))

    def popular_queries(self, limit: int) -> list[tuple[str, int]]:
        with self._conn() as c:
            return c.execute("SELECT lower(query), COUNT(*) AS k FROM searches WHERE n_results > 0 "
                             "GROUP BY lower(query) ORDER BY k DESC LIMIT ?", (limit,)).fetchall()
