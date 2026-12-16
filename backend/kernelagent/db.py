"""SQLite persistence: one file, ``<data dir>/state.db``, in WAL mode.

One connection is shared by the whole process and every call runs in one short transaction under a lock, so calls
from the event loop and from worker threads never interleave. Values never become part of an SQL text: they are
always parameters. Column names come from this code.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Iterator

from .schema import MIGRATIONS

INCIDENT_TEXT = ("title", "symptom", "cause", "resolution", "lesson")
STORED_APART = ("mid", "created_at")      # columns of a message row, added when it is read; never part of its body
TOOL_OUTPUT_KEPT = 400                    # characters of an old tool result that retention leaves in place
RETENTION = {"tool_output_days": 30, "chat_days": 0, "audit_days": 365, "runs": 50}     # 0 keeps for ever
_JSON = {"tags", "hosts", "allow_tools", "deny_tools", "config", "channels", "settings", "preferences", "delivered",
         "plan", "result", "suggestions", "value"}
_BOOL = {"is_default", "fallback", "become", "enabled", "on_approval"}
_COLUMN = re.compile(r"^[a-z_]+$")

Conflict = sqlite3.IntegrityError
CLIENT_IP: ContextVar[str] = ContextVar("client_ip", default="")      # set per request; ends up in the audit log


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def _dumps(value: Any) -> str:
    return json.dumps(value).replace("\\u0000", "")


def _adapt(fields: dict) -> dict:
    out = {}
    for key, value in fields.items():
        if key in _JSON:
            value = None if value is None else _dumps(value)
        elif isinstance(value, str):
            value = value.replace("\x00", "")
        out[key] = value
    return out


def _row(cursor: sqlite3.Cursor, values: tuple) -> dict:
    row = {}
    for (name, *_), value in zip(cursor.description, values):
        if name in _JSON and isinstance(value, str):
            value = json.loads(value)
        elif name in _BOOL and value is not None:
            value = bool(value)
        row[name] = value
    return row


def _col(name: str) -> str:
    assert _COLUMN.match(name), name
    return f'"{name}"'


class Database:
    """Everything KernelAgent stores, in one SQLite file."""

    def __init__(self, path: Path | str):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None, timeout=10)
        self._conn.row_factory = _row
        self._lock = threading.RLock()
        for pragma in ("journal_mode = WAL", "foreign_keys = ON", "synchronous = NORMAL", "busy_timeout = 10000"):
            self._conn.execute(f"PRAGMA {pragma}")
        self._migrate()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            self._conn.execute("COMMIT")

    def _all(self, query: str, args: tuple | dict = ()) -> list[dict]:
        with self._tx() as conn:
            return conn.execute(query, args).fetchall()

    def _one(self, query: str, args: tuple | dict = ()) -> dict | None:
        with self._tx() as conn:
            return conn.execute(query, args).fetchone()

    def _run(self, query: str, args: tuple | dict = ()) -> int:
        with self._tx() as conn:
            return conn.execute(query, args).rowcount

    @staticmethod
    def _insert(conn: sqlite3.Connection, table: str, row: dict) -> dict:
        cols = ", ".join(_col(k) for k in row)
        marks = ", ".join("?" for _ in row)
        return conn.execute(f"INSERT INTO {_col(table)} ({cols}) VALUES ({marks}) RETURNING *",
                            tuple(_adapt(row).values())).fetchone()

    @staticmethod
    def _update(conn: sqlite3.Connection, table: str, fields: dict, where: dict) -> dict | None:
        sets = ", ".join(f"{_col(k)} = ?" for k in fields)
        cond = " AND ".join(f"{_col(k)} = ?" for k in where)
        return conn.execute(f"UPDATE {_col(table)} SET {sets} WHERE {cond} RETURNING *",
                            (*_adapt(fields).values(), *where.values())).fetchone()

    def _migrate(self) -> None:
        with self._tx() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER PRIMARY KEY, applied_at REAL NOT NULL)")
            done = conn.execute("SELECT COALESCE(MAX(version), 0) AS v FROM schema_version").fetchone()["v"]
            for version, statements in enumerate(MIGRATIONS, 1):
                if version > done:
                    for statement in _statements(statements):
                        conn.execute(statement)
                    conn.execute("INSERT INTO schema_version VALUES (?, ?)", (version, time.time()))

    # ── settings ───────────────────────────────────────────────────────────
    def get_setting(self, name: str) -> dict:
        return self._one("SELECT value, secret_enc FROM settings WHERE name = ?", (name,)) or {"value": {}, "secret_enc": ""}

    def set_setting(self, name: str, value: dict, secret_enc: str = "") -> None:
        self._run("INSERT INTO settings (name, value, secret_enc) VALUES (?, ?, ?) "
                  "ON CONFLICT (name) DO UPDATE SET value = excluded.value, secret_enc = excluded.secret_enc",
                  (name, _dumps(value), secret_enc))

    def retention(self) -> dict:
        return {**RETENTION, **(self.get_setting("retention")["value"] or {})}

    # ── chats and messages ─────────────────────────────────────────────────
    def create_session(self, title: str = "New chat", kind: str = "chat", profile: str = "") -> dict:
        now = time.time()
        with self._tx() as conn:
            return self._insert(conn, "chats", {"id": new_id(), "title": title, "kind": kind, "profile": profile,
                                                "created_at": now, "updated_at": now})

    def list_sessions(self) -> list[dict]:
        return self._all("SELECT id, title, kind, profile, created_at, updated_at FROM chats ORDER BY updated_at DESC LIMIT 500")

    def get_session(self, sid: str) -> dict | None:
        return self._one("SELECT * FROM chats WHERE id = ?", (sid,))

    def rename_session(self, sid: str, title: str) -> None:
        self._run("UPDATE chats SET title = ? WHERE id = ?", (title[:120].replace("\x00", ""), sid))

    def set_session_profile(self, sid: str, profile: str) -> None:
        self._run("UPDATE chats SET profile = ? WHERE id = ?", (profile, sid))

    def delete_session(self, sid: str) -> None:
        self._run("DELETE FROM chats WHERE id = ?", (sid,))

    def add_messages(self, sid: str, messages: list[dict]) -> list[int]:
        """Append messages atomically so a tool call is never stored without its result. Returns their ids."""
        now, ids = time.time(), []
        with self._tx() as conn:
            for m in messages:
                body = {k: v for k, v in m.items() if k not in STORED_APART}
                ids.append(conn.execute("INSERT INTO messages (chat_id, role, body, created_at) VALUES (?, ?, ?, ?) RETURNING id",
                                        (sid, m["role"], _dumps(body), now)).fetchone()["id"])
            conn.execute("UPDATE chats SET updated_at = ? WHERE id = ?", (now, sid))
        return ids

    def get_messages(self, sid: str) -> list[dict]:
        rows = self._all("SELECT id, body, created_at FROM messages WHERE chat_id = ? ORDER BY id", (sid,))
        return [{**json.loads(r["body"]), "created_at": r["created_at"], "mid": r["id"]} for r in rows]

    def message_role(self, sid: str, mid: int) -> str | None:
        row = self._one("SELECT role FROM messages WHERE chat_id = ? AND id = ?", (sid, mid))
        return row["role"] if row else None

    def truncate_messages(self, sid: str, mid: int) -> int:
        """Remove message `mid` and everything after it, with the suggestions that belonged to the removed answer
        and a summary that covers removed messages. Returns how many messages went."""
        with self._tx() as conn:
            removed = conn.execute("DELETE FROM messages WHERE chat_id = ? AND id >= ?", (sid, mid)).rowcount
            conn.execute("UPDATE chats SET suggestions = NULL WHERE id = ?", (sid,))
            conn.execute("UPDATE chats SET summary = '', summary_upto = 0, compacted_at = 0 WHERE id = ? AND summary_upto >= ?",
                         (sid, mid))
        return removed

    def set_summary(self, sid: str, summary: str, upto: int, newest: int) -> None:
        self._run("UPDATE chats SET summary = ?, summary_upto = ?, compacted_at = ? WHERE id = ?",
                  (summary.replace("\x00", ""), upto, newest, sid))

    def set_suggestions(self, sid: str, at: int, items: list[str]) -> None:
        self._run("UPDATE chats SET suggestions = ? WHERE id = ?", (_dumps({"at": at, "items": items}), sid))

    def get_suggestions(self, sid: str) -> tuple[int, list[str]] | None:
        row = self._one("SELECT suggestions FROM chats WHERE id = ?", (sid,))
        stored = row and row["suggestions"]
        return (stored["at"], stored["items"]) if stored else None

    def trim_tool_outputs(self, before: float) -> int:
        """Cut old tool results down to their first lines and drop provider-native copies of old replies. The
        conversation itself (questions, answers, which commands ran) stays."""
        changed = 0
        with self._tx() as conn:
            rows = conn.execute("SELECT id, body FROM messages WHERE created_at < ? AND json_extract(body, '$.trimmed') IS NULL "
                                "AND (role = 'tool' OR json_type(body, '$.raw') IS NOT NULL) ORDER BY id LIMIT 5000",
                                (before,)).fetchall()
            for row in rows:
                body = {k: v for k, v in json.loads(row["body"]).items() if k != "raw"}
                if body["role"] == "tool":
                    text = body.get("content") or ""
                    if len(text) > TOOL_OUTPUT_KEPT:
                        body["content"] = text[:TOOL_OUTPUT_KEPT] + f"\n… [{len(text) - TOOL_OUTPUT_KEPT} older characters removed by the retention setting]"
                    body["meta"] = {k: v for k, v in (body.get("meta") or {}).items() if k != "chart"}
                body["trimmed"] = True
                conn.execute("UPDATE messages SET body = ? WHERE id = ?", (_dumps(body), row["id"]))
                changed += 1
        return changed

    # ── approvals ──────────────────────────────────────────────────────────
    def create_approval(self, session_id: str | None, title: str, risk: str, plan: dict, requested_by: str = "") -> dict:
        with self._tx() as conn:
            return self._insert(conn, "approvals", {
                "id": new_id(), "session_id": session_id, "requested_by": requested_by, "status": "pending",
                "risk": risk, "title": title, "plan": plan, "created_at": time.time()})

    def get_approval(self, aid: str) -> dict | None:
        return self._one("SELECT * FROM approvals WHERE id = ?", (aid,))

    def list_approvals(self, status: str | None = None, session_id: str | None = None, limit: int = 100) -> list[dict]:
        wanted = status.split(",") if status else []
        marks = ", ".join("?" for _ in wanted) or "''"
        return self._all(f"SELECT * FROM approvals WHERE (? = 0 OR status IN ({marks})) AND (? IS NULL OR session_id = ?) "
                         "ORDER BY created_at DESC LIMIT ?", (len(wanted), *wanted, session_id, session_id, limit))

    def transition_approval(self, aid: str, from_status: tuple[str, ...], to_status: str, **fields: Any) -> bool:
        """Compare-and-set status change. Returns False if the approval was not in `from_status`."""
        fields = {"status": to_status, **fields}
        sets = ", ".join(f"{_col(k)} = ?" for k in fields)
        marks = ", ".join("?" for _ in from_status)
        return self._run(f"UPDATE approvals SET {sets} WHERE id = ? AND status IN ({marks})",
                         (*_adapt(fields).values(), aid, *from_status)) == 1

    def interrupt_approvals(self) -> int:
        """At startup: a run that was going on when the engine stopped needs a person to look at the hosts."""
        return self._run("UPDATE approvals SET status = 'interrupted', note = 'KernelAgent restarted while this was running; verify the "
                         "hosts manually.' WHERE status IN ('executing', 'rolling_back')")

    def save_approval_result(self, aid: str, result: dict) -> None:
        self._run("UPDATE approvals SET result = ? WHERE id = ?", (_dumps(result), aid))

    # ── LLM providers ──────────────────────────────────────────────────────
    def list_providers(self) -> list[dict]:
        return self._all("SELECT * FROM llm_providers ORDER BY created_at")

    def get_provider(self, pid: str) -> dict | None:
        return self._one("SELECT * FROM llm_providers WHERE id = ?", (pid,))

    def default_provider(self) -> dict | None:
        return self._one("SELECT * FROM llm_providers ORDER BY is_default DESC, created_at LIMIT 1")

    def provider_chain(self) -> list[dict]:
        """The default provider, then the ones marked as fallback in the order they were added."""
        rows = self._all("SELECT * FROM llm_providers ORDER BY is_default DESC, created_at")
        return rows[:1] + [r for r in rows[1:] if r["fallback"]]

    def upsert_provider(self, pid: str | None, fields: dict) -> dict:
        with self._tx() as conn:
            row = self._update(conn, "llm_providers", fields, {"id": pid}) if pid else None
            if row is None:
                first = conn.execute("SELECT COUNT(*) AS n FROM llm_providers").fetchone()["n"] == 0
                row = self._insert(conn, "llm_providers", {"id": new_id(), "created_at": time.time(), "is_default": first, **fields})
            return row

    def set_default_provider(self, pid: str) -> None:
        self._run("UPDATE llm_providers SET is_default = (id = ?)", (pid,))

    def delete_provider(self, pid: str) -> None:
        with self._tx() as conn:
            row = conn.execute("DELETE FROM llm_providers WHERE id = ? RETURNING is_default", (pid,)).fetchone()
            if row and row["is_default"]:
                conn.execute("UPDATE llm_providers SET is_default = 1 WHERE id = "
                             "(SELECT id FROM llm_providers ORDER BY created_at LIMIT 1)")

    # ── reports ────────────────────────────────────────────────────────────
    def save_report(self, title: str, markdown: str, chat_id: str | None, created_by: str, hosts: list[str], kind: str = "rca") -> dict:
        with self._tx() as conn:
            return self._insert(conn, "reports", {"id": new_id(), "chat_id": chat_id, "created_at": time.time(),
                                                  "created_by": created_by, "kind": kind, "title": title, "hosts": hosts, "markdown": markdown})

    def get_report(self, report_id: str) -> dict | None:
        return self._one("SELECT * FROM reports WHERE id = ?", (report_id,))

    def list_reports(self, limit: int = 100) -> list[dict]:
        return self._all("SELECT id, chat_id, created_at, created_by, kind, title, hosts FROM reports ORDER BY created_at DESC LIMIT ?", (limit,))

    # ── incident memory ────────────────────────────────────────────────────
    def save_incident(self, fields: dict, incident_id: str | None = None) -> dict:
        """Insert, or update the given fields of an existing incident, and refresh its search entry."""
        now = time.time()
        with self._tx() as conn:
            row = self._update(conn, "incidents", {**fields, "updated_at": now}, {"id": incident_id}) if incident_id else None
            if row is None:
                row = self._insert(conn, "incidents", {"id": new_id(), "created_at": now, "updated_at": now, **fields})
            body = "\n".join([*(row[k] for k in INCIDENT_TEXT), " ".join(row["hosts"]), " ".join(row["tags"]), row["outcome"]])
            conn.execute("DELETE FROM incidents_fts WHERE id = ?", (row["id"],))
            conn.execute("INSERT INTO incidents_fts (id, body) VALUES (?, ?)", (row["id"], body))
        return row

    def get_incident(self, incident_id: str) -> dict | None:
        return self._one("SELECT * FROM incidents WHERE id = ?", (incident_id,))

    def incident_for_approval(self, approval_id: str) -> dict | None:
        return self._one("SELECT * FROM incidents WHERE approval_id = ?", (approval_id,))

    def list_incidents(self, limit: int = 100) -> list[dict]:
        return self._all("SELECT * FROM incidents ORDER BY updated_at DESC LIMIT ?", (limit,))

    def search_incidents(self, words: list[str], limit: int = 10) -> list[dict]:
        """Incidents that contain any of the words, best match first."""
        terms = [w.replace('"', " ").strip() for w in words]
        wanted = " OR ".join(f'"{t}"' for t in terms if t)
        if not wanted:
            return []
        return self._all("SELECT i.* FROM incidents_fts f JOIN incidents i ON i.id = f.id WHERE incidents_fts MATCH ? "
                         "ORDER BY bm25(incidents_fts), i.updated_at DESC LIMIT ?", (wanted, limit))

    def count_incidents(self) -> int:
        return self._one("SELECT COUNT(*) AS n FROM incidents")["n"]           # type: ignore[index]

    def delete_incident(self, incident_id: str) -> bool:
        with self._tx() as conn:
            conn.execute("DELETE FROM incidents_fts WHERE id = ?", (incident_id,))
            return conn.execute("DELETE FROM incidents WHERE id = ?", (incident_id,)).rowcount > 0

    # ── curated memory ─────────────────────────────────────────────────────
    def get_memory(self, scope: str = "environment") -> str:
        row = self._one("SELECT body FROM memory WHERE scope = ?", (scope,))
        return row["body"] if row else ""

    def set_memory(self, body: str, scope: str = "environment") -> None:
        self._run("INSERT INTO memory (scope, body, updated_at) VALUES (?, ?, ?) "
                  "ON CONFLICT (scope) DO UPDATE SET body = excluded.body, updated_at = excluded.updated_at",
                  (scope, body.replace("\x00", ""), time.time()))

    # ── connections ────────────────────────────────────────────────────────
    def _upsert_named(self, table: str, name: str, fields: dict) -> None:
        with self._tx() as conn:
            if self._update(conn, table, fields, {"name": name}) is None:
                self._insert(conn, table, {"name": name, "created_at": time.time(), **fields})

    def save_host(self, name: str, fields: dict) -> None:
        self._upsert_named("hosts", name, fields)

    def get_host(self, name: str) -> dict | None:
        return self._one("SELECT * FROM hosts WHERE name = ?", (name,))

    def list_hosts(self) -> list[dict]:
        return self._all("SELECT * FROM hosts ORDER BY name")

    def delete_host(self, name: str) -> bool:
        return self._run("DELETE FROM hosts WHERE name = ?", (name,)) > 0

    def save_mcp_server(self, name: str, fields: dict) -> None:
        self._upsert_named("mcp_servers", name, fields)

    def get_mcp_server(self, name: str) -> dict | None:
        return self._one("SELECT * FROM mcp_servers WHERE name = ?", (name,))

    def list_mcp_servers(self) -> list[dict]:
        return self._all("SELECT * FROM mcp_servers ORDER BY name")

    def delete_mcp_server(self, name: str) -> bool:
        return self._run("DELETE FROM mcp_servers WHERE name = ?", (name,)) > 0

    def get_secret(self, name: str) -> dict | None:
        return self._one("SELECT value_enc, public FROM secrets WHERE name = ?", (name,))

    def add_secret(self, name: str, value_enc: str, public: str = "") -> dict:
        """Store a secret unless there is one already, and return the one that is stored."""
        self._run("INSERT INTO secrets (name, value_enc, public) VALUES (?, ?, ?) ON CONFLICT DO NOTHING", (name, value_enc, public))
        return self.get_secret(name)                                           # type: ignore[return-value]

    # ── skill usage ────────────────────────────────────────────────────────
    def touch_skill(self, name: str) -> None:
        self._run("INSERT INTO skill_usage (name, views, last_used) VALUES (?, 1, ?) "
                  "ON CONFLICT (name) DO UPDATE SET views = skill_usage.views + 1, last_used = excluded.last_used",
                  (name, time.time()))

    def skill_usage(self) -> dict[str, dict]:
        return {r["name"]: r for r in self._all("SELECT * FROM skill_usage")}

    def forget_skill(self, name: str) -> None:
        self._run("DELETE FROM skill_usage WHERE name = ?", (name,))

    # ── notification channels ──────────────────────────────────────────────
    def list_channels(self) -> list[dict]:
        return self._all("SELECT * FROM channels ORDER BY created_at")

    def get_channel(self, cid: str) -> dict | None:
        return self._one("SELECT * FROM channels WHERE id = ?", (cid,))

    def save_channel(self, cid: str | None, fields: dict) -> dict:
        with self._tx() as conn:
            row = self._update(conn, "channels", fields, {"id": cid}) if cid else None
            return row or self._insert(conn, "channels", {"id": new_id(), "created_at": time.time(), **fields})

    def delete_channel(self, cid: str) -> bool:
        with self._tx() as conn:
            for row in conn.execute("SELECT id, channels FROM schedules").fetchall():
                if cid in row["channels"]:
                    conn.execute("UPDATE schedules SET channels = ? WHERE id = ?",
                                 (_dumps([c for c in row["channels"] if c != cid]), row["id"]))
            return conn.execute("DELETE FROM channels WHERE id = ?", (cid,)).rowcount > 0

    # ── schedules ──────────────────────────────────────────────────────────
    def list_schedules(self) -> list[dict]:
        return self._all("SELECT s.*, (SELECT status FROM schedule_runs r WHERE r.schedule_id = s.id ORDER BY started_at DESC LIMIT 1) AS last_status, "
                         "(SELECT started_at FROM schedule_runs r WHERE r.schedule_id = s.id ORDER BY started_at DESC LIMIT 1) AS last_run "
                         "FROM schedules s ORDER BY s.created_at")

    def get_schedule(self, sid: str) -> dict | None:
        return self._one("SELECT * FROM schedules WHERE id = ?", (sid,))

    def save_schedule(self, sid: str | None, fields: dict) -> dict:
        with self._tx() as conn:
            row = self._update(conn, "schedules", fields, {"id": sid}) if sid else None
            return row or self._insert(conn, "schedules", {"id": new_id(), "created_at": time.time(), **fields})

    def delete_schedule(self, sid: str) -> bool:
        return self._run("DELETE FROM schedules WHERE id = ?", (sid,)) > 0

    def due_schedules(self, now: float, next_run, limit: int = 10) -> list[dict]:
        """Claim the schedules whose time has come. The next time is set in the same transaction, before anything
        runs: a task is started at most once per appointment, also after a crash in between."""
        with self._tx() as conn:
            rows = conn.execute("SELECT * FROM schedules WHERE enabled AND next_run <= ? ORDER BY next_run LIMIT ?",
                                (now, limit)).fetchall()
            for row in rows:
                following = next_run(row, now)
                conn.execute("UPDATE schedules SET next_run = ?, enabled = ? WHERE id = ?", (following, following is not None, row["id"]))
            return rows

    def add_run(self, schedule_id: str, trigger: str) -> dict | None:
        """Open a run, unless one of this schedule is still going."""
        with self._tx() as conn:
            if conn.execute("SELECT 1 FROM schedule_runs WHERE schedule_id = ? AND status = 'running'", (schedule_id,)).fetchone():
                return None
            return self._insert(conn, "schedule_runs", {"id": new_id(), "schedule_id": schedule_id, "trigger": trigger,
                                                        "status": "running", "started_at": time.time()})

    def update_run(self, run_id: str, **fields: Any) -> None:
        with self._tx() as conn:
            self._update(conn, "schedule_runs", fields, {"id": run_id})

    def list_runs(self, schedule_id: str, limit: int = 20) -> list[dict]:
        return self._all("SELECT * FROM schedule_runs WHERE schedule_id = ? ORDER BY started_at DESC LIMIT ?", (schedule_id, limit))

    def interrupt_runs(self) -> int:
        return self._run("UPDATE schedule_runs SET status = 'interrupted', error = 'KernelAgent was stopped during this run', "
                         "finished_at = ? WHERE status = 'running'", (time.time(),))

    # ── audit ──────────────────────────────────────────────────────────────
    @staticmethod
    def _seal(previous: str, ts: float, actor: str, ip: str, action: str, detail: str) -> str:
        return hashlib.sha256("\x1f".join((previous, repr(ts), actor, ip, action, detail)).encode()).hexdigest()

    def audit(self, actor: str, action: str, detail: dict | None = None) -> None:
        """Append an entry. Each one carries a hash over itself and the entry before it, so a change or a gap made
        behind KernelAgent's back shows up in `verify_audit`."""
        ts, text = time.time(), _dumps(detail or {})
        actor, ip = actor.replace("\x00", ""), CLIENT_IP.get()[:64]
        with self._tx() as conn:
            last = conn.execute("SELECT hash FROM audit ORDER BY id DESC LIMIT 1").fetchone()
            conn.execute("INSERT INTO audit (ts, actor, ip, action, detail, hash) VALUES (?, ?, ?, ?, ?, ?)",
                         (ts, actor, ip, action, text, self._seal(last["hash"] if last else "", ts, actor, ip, action, text)))

    def list_audit(self, limit: int = 200) -> list[dict]:
        rows = self._all("SELECT id, ts, actor, ip, action, detail FROM audit ORDER BY id DESC LIMIT ?", (limit,))
        return [{**r, "detail": json.loads(r["detail"])} for r in rows]

    def verify_audit(self) -> dict:
        """Recompute the chain. The oldest entry left by retention is the anchor and cannot itself be checked."""
        rows = self._all("SELECT id, ts, actor, ip, action, detail, hash FROM audit ORDER BY id")
        for before, row in zip(rows, rows[1:]):
            if self._seal(before["hash"], row["ts"], row["actor"], row["ip"], row["action"], row["detail"]) != row["hash"]:
                return {"ok": False, "entries": len(rows), "broken_at": row["id"]}
        return {"ok": True, "entries": len(rows), "broken_at": None}

    # ── retention ──────────────────────────────────────────────────────────
    def prune(self, now: float | None = None) -> dict:
        """Drop what is no longer needed, as set under Settings (see RETENTION)."""
        now = now or time.time()
        keep = self.retention()
        counts = {"tool_outputs": 0, "chats": 0, "audit": 0, "runs": 0}
        if keep["tool_output_days"]:
            counts["tool_outputs"] = self.trim_tool_outputs(now - keep["tool_output_days"] * 86400)
        with self._tx() as conn:
            if keep["chat_days"]:
                counts["chats"] += conn.execute("DELETE FROM chats WHERE updated_at < ?", (now - keep["chat_days"] * 86400,)).rowcount
            if keep["audit_days"]:
                counts["audit"] += conn.execute("DELETE FROM audit WHERE ts < ?", (now - keep["audit_days"] * 86400,)).rowcount
            counts["runs"] += conn.execute(
                "DELETE FROM schedule_runs WHERE id IN (SELECT id FROM (SELECT id, ROW_NUMBER() OVER "
                "(PARTITION BY schedule_id ORDER BY started_at DESC) AS n FROM schedule_runs) WHERE n > ?)", (keep["runs"],)).rowcount
            # The chat of a scheduled run goes with its run, unless somebody went on talking in it.
            counts["chats"] += conn.execute("DELETE FROM chats WHERE kind = 'schedule' AND updated_at < ? AND NOT EXISTS "
                                            "(SELECT 1 FROM schedule_runs r WHERE r.chat_id = chats.id)", (now - 30 * 86400,)).rowcount
        return counts


def _statements(script: str) -> list[str]:
    """Split a migration into statements, keeping trigger bodies (BEGIN … END;) whole."""
    out, buffer = [], ""
    for line in script.splitlines(keepends=True):
        buffer += line
        if sqlite3.complete_statement(buffer):
            if buffer.strip():
                out.append(buffer.strip())
            buffer = ""
    if buffer.strip():
        out.append(buffer.strip())
    return out
