"""Knowledge base store: SQLite FTS5 (BM25) over sections of official SUSE documentation.

Full-text search needs no embedding model or network access at query time, and product names,
command names and error strings - what operators actually search for - match exactly.
"""
from __future__ import annotations

import re
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL,
    product TEXT NOT NULL,
    doc_title TEXT NOT NULL,
    section TEXT NOT NULL,
    url TEXT NOT NULL,
    body TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chunks_source ON chunks(source);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    section, body, doc_title, content='chunks', content_rowid='id', tokenize='porter unicode61'
);
CREATE TABLE IF NOT EXISTS sources (
    key TEXT PRIMARY KEY,
    product TEXT NOT NULL,
    url TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    chunks INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT '',
    fetched_at REAL
);
"""

_STOP = set("""a an and are as at be but by can do does for from how i if in into is it its my of on or our
 should so than that the their then there these this to was we what when where which who why will with you your
 not no have has had using use""".split())


def fts_query(text: str) -> str:
    """Free text to an FTS5 OR-query of quoted terms (quoting neutralises FTS operators)."""
    terms = [t for t in re.findall(r"[A-Za-z0-9]+", text.lower()) if t not in _STOP and len(t) > 1]
    seen = list(dict.fromkeys(terms))[:24]
    return " OR ".join(f'"{t}"' for t in seen)


class KnowledgeBase:
    def __init__(self, path: Path | str):
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        self._conn.executescript(SCHEMA)

    def close(self) -> None:
        self._conn.close()

    def replace_source(self, key: str, product: str, url: str, title: str, chunks: list[dict]) -> None:
        """Atomically swap all chunks of one source document."""
        with self._lock, self._conn:
            for row in self._conn.execute("SELECT id, section, body, doc_title FROM chunks WHERE source=?", (key,)):
                self._conn.execute(
                    "INSERT INTO chunks_fts(chunks_fts, rowid, section, body, doc_title) VALUES('delete',?,?,?,?)",
                    (row["id"], row["section"], row["body"], row["doc_title"]),
                )
            self._conn.execute("DELETE FROM chunks WHERE source=?", (key,))
            for c in chunks:
                cur = self._conn.execute(
                    "INSERT INTO chunks (source, product, doc_title, section, url, body) VALUES (?,?,?,?,?,?)",
                    (key, product, title, c["section"], c["url"], c["body"]),
                )
                self._conn.execute(
                    "INSERT INTO chunks_fts(rowid, section, body, doc_title) VALUES (?,?,?,?)",
                    (cur.lastrowid, c["section"], c["body"], title),
                )
            self._conn.execute(
                "INSERT INTO sources (key, product, url, title, chunks, status, fetched_at) VALUES (?,?,?,?,?,?,?) "
                "ON CONFLICT(key) DO UPDATE SET product=excluded.product, url=excluded.url, title=excluded.title, "
                "chunks=excluded.chunks, status=excluded.status, fetched_at=excluded.fetched_at",
                (key, product, url, title, len(chunks), "ok", time.time()),
            )

    def prune(self, keep: set[str]) -> None:
        """Drop documents that are no longer listed in sources.yaml."""
        with self._lock:
            stale = [r["key"] for r in self._conn.execute("SELECT key FROM sources") if r["key"] not in keep]
            stale += [r["source"] for r in self._conn.execute("SELECT DISTINCT source FROM chunks")
                      if r["source"] not in keep and r["source"] not in stale]
        for key in stale:
            self.replace_source(key, "", "", "", [])
            with self._lock, self._conn:
                self._conn.execute("DELETE FROM sources WHERE key=?", (key,))

    def mark_failed(self, key: str, product: str, url: str, error: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO sources (key, product, url, status, fetched_at) VALUES (?,?,?,?,?) "
                "ON CONFLICT(key) DO UPDATE SET status=excluded.status, fetched_at=excluded.fetched_at",
                (key, product, url, f"error: {error}"[:300], time.time()),
            )

    def search(self, query: str, product: str | None = None, limit: int = 6) -> list[dict]:
        match = fts_query(query)
        if not match:
            return []
        sql = (
            "SELECT c.id, c.product, c.doc_title, c.section, c.url, "
            "snippet(chunks_fts, 1, '', '', ' … ', 48) AS snippet, "
            "bm25(chunks_fts, 6.0, 1.0, 2.0) AS score "
            "FROM chunks_fts JOIN chunks c ON c.id = chunks_fts.rowid WHERE chunks_fts MATCH ?"
        )
        args: list = [match]
        if product:
            products = [p.strip() for p in product.split(",") if p.strip()]
            sql += f" AND c.product IN ({','.join('?' for _ in products)})"
            args += products
        sql += " ORDER BY score LIMIT ?"
        args.append(max(1, min(limit, 20)))
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, args).fetchall()]

    def get(self, chunk_id: int) -> dict | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM chunks WHERE id=?", (chunk_id,)).fetchone()
            return dict(row) if row else None

    def status(self) -> dict:
        with self._lock:
            sources = [dict(r) for r in self._conn.execute("SELECT * FROM sources ORDER BY product, key")]
            total = self._conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        products: dict[str, int] = {}
        for s in sources:
            products[s["product"]] = products.get(s["product"], 0) + s["chunks"]
        return {"chunks": total, "products": products, "sources": sources}
