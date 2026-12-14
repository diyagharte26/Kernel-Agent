"""PostgreSQL persistence.

:class:`Database` is the installation's view: organisations, accounts, sign-in sessions, due schedules. Everything
that belongs to one organisation goes through :class:`OrgDatabase` (``database.org(org_id)``). Both run each call
in one short transaction that first tells PostgreSQL whose data may be touched (see ``schema.py``), so the row level
security policies apply to every statement.

Values never become part of an SQL text: they are always parameters. Column names come from this code; where a
dictionary supplies them they are quoted with ``psycopg.sql.Identifier``.
"""
from __future__ import annotations

import hashlib
import json
import time
import uuid
from contextvars import ContextVar
from contextlib import contextmanager
from typing import Any, Iterator

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Json, Jsonb
from psycopg_pool import ConnectionPool

from .schema import MIGRATIONS

INCIDENT_TEXT = ("title", "symptom", "cause", "resolution", "lesson")
STORED_APART = ("mid", "created_at")      # columns of a message row, added when it is read; never part of its body
DEFAULT_ORG = "default"
TOOL_OUTPUT_KEPT = 400                    # characters of an old tool result that retention leaves in place
RETENTION = {"tool_output_days": 30, "chat_days": 0, "audit_days": 365, "runs": 50}     # 0 keeps for ever
_MIGRATION_LOCK = 7_235_001
_JSONB = {"tags", "hosts", "allow_tools", "deny_tools", "config", "channels", "settings", "preferences", "delivered"}

Conflict = psycopg.errors.UniqueViolation
CLIENT_IP: ContextVar[str] = ContextVar("client_ip", default="")      # set per request; ends up in the audit log


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def _dumps(value: Any) -> str:
    # Command output can hold NUL characters, which PostgreSQL does not store.
    return json.dumps(value).replace("\\u0000", "")


def _adapt(fields: dict) -> dict:
    out = {}
    for key, value in fields.items():
        if key in _JSONB:
            value = Jsonb(value, dumps=_dumps)
        elif isinstance(value, str):
            value = value.replace("\x00", "")
        out[key] = value
    return out


class _Scoped:
    """Runs statements in a transaction that is bound to one organisation, or to the installation as a whole."""

    def __init__(self, pool: ConnectionPool, org_id: str | None):
        self._pool, self.org_id = pool, org_id

    @contextmanager
    def _tx(self) -> Iterator[psycopg.Connection]:
        with self._pool.connection() as conn:
            conn.execute("SELECT set_config('app.org_id', %s, true), set_config('app.system', %s, true)",
                         (self.org_id or "", "off" if self.org_id else "on"))
            yield conn

    def _all(self, query, args: tuple | dict = ()) -> list[dict]:
        with self._tx() as conn:
            return conn.execute(query, args).fetchall()

    def _one(self, query, args: tuple | dict = ()) -> dict | None:
        with self._tx() as conn:
            return conn.execute(query, args).fetchone()

    def _run(self, query, args: tuple | dict = ()) -> int:
        with self._tx() as conn:
            return conn.execute(query, args).rowcount

    @staticmethod
    def _insert(conn: psycopg.Connection, table: str, row: dict) -> dict:
        query = sql.SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING *").format(
            sql.Identifier(table), sql.SQL(", ").join(map(sql.Identifier, row)),
            sql.SQL(", ").join(sql.Placeholder() for _ in row))
        return conn.execute(query, tuple(_adapt(row).values())).fetchone()      # type: ignore[return-value]

    @staticmethod
    def _update(conn: psycopg.Connection, table: str, fields: dict, where: dict) -> dict | None:
        query = sql.SQL("UPDATE {} SET {} WHERE {} RETURNING *").format(
            sql.Identifier(table),
            sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(k)) for k in fields),
            sql.SQL(" AND ").join(sql.SQL("{} = %s").format(sql.Identifier(k)) for k in where))
        return conn.execute(query, (*_adapt(fields).values(), *where.values())).fetchone()


class Database(_Scoped):
    """The installation: connection pool, migrations, organisations, accounts and what runs across organisations."""

    def __init__(self, dsn: str, max_connections: int = 10):
        if not dsn:
            raise RuntimeError("ENGINE_DATABASE_URL is not set. Run ./run.sh db to start PostgreSQL in Docker, or "
                               "point it at a server of your own (postgresql://user:password@host:5432/name)")
        pool = ConnectionPool(dsn, min_size=1, max_size=max_connections, open=False, timeout=10,
                              check=ConnectionPool.check_connection,       # survives a restart of the server
                              kwargs={"row_factory": dict_row, "connect_timeout": 5, "application_name": "syspilot-engine",
                                      "options": "-c statement_timeout=15000 -c idle_in_transaction_session_timeout=30000"})
        super().__init__(pool, None)
        pool.open()
        try:
            pool.wait(timeout=10)
        except Exception as exc:
            pool.close()
            raise RuntimeError("PostgreSQL cannot be reached with ENGINE_DATABASE_URL. Is it running? ./run.sh db "
                               "starts the bundled one") from exc
        self._migrate()

    def close(self) -> None:
        self._pool.close()

    def org(self, org_id: str) -> OrgDatabase:
        return OrgDatabase(self._pool, org_id)

    def _migrate(self) -> None:
        with self._tx() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(%s)", (_MIGRATION_LOCK,))
            role = conn.execute("SELECT rolsuper OR rolbypassrls AS unbound FROM pg_roles WHERE rolname = current_user").fetchone()
            if role["unbound"]:
                raise RuntimeError("The database role in ENGINE_DATABASE_URL is a superuser or may bypass row level "
                                   "security, which would switch off the separation between organisations. Use an "
                                   "ordinary role that owns the database")
            conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER PRIMARY KEY, applied_at DOUBLE PRECISION NOT NULL)")
            done = conn.execute("SELECT COALESCE(MAX(version), 0) AS v FROM schema_version").fetchone()["v"]
            for version, statements in enumerate(MIGRATIONS, 1):
                if version > done:
                    conn.execute(statements)
                    conn.execute("INSERT INTO schema_version VALUES (%s, %s)", (version, time.time()))
            conn.execute("INSERT INTO orgs (id, name, private_network, created_at) VALUES (%s, %s, TRUE, %s) "
                         "ON CONFLICT DO NOTHING", (DEFAULT_ORG, "My organisation", time.time()))

    # ── organisations ──────────────────────────────────────────────────────
    def create_org(self, name: str, private_network: bool = False) -> dict:
        with self._tx() as conn:
            return self._insert(conn, "orgs", {"id": new_id(), "name": name, "private_network": private_network,
                                               "created_at": time.time()})

    def get_org(self, org_id: str) -> dict | None:
        return self._one("SELECT * FROM orgs WHERE id = %s", (org_id,))

    def list_orgs(self) -> list[dict]:
        return self._all("SELECT o.*, (SELECT COUNT(*) FROM users u WHERE u.org_id = o.id) AS members "
                         "FROM orgs o ORDER BY created_at")

    def update_org(self, org_id: str, **fields: Any) -> dict | None:
        with self._tx() as conn:
            return self._update(conn, "orgs", fields, {"id": org_id})

    def delete_org(self, org_id: str) -> bool:
        with self._tx() as conn:
            conn.execute("SELECT set_config('app.retention', 'on', true)")
            return conn.execute("DELETE FROM orgs WHERE id = %s", (org_id,)).rowcount > 0

    # ── accounts ───────────────────────────────────────────────────────────
    def create_user(self, org_id: str, email: str, name: str, role: str, password_hash: str = "",
                    google_sub: str | None = None, verified: bool = False, platform_admin: bool = False,
                    must_verify: bool = False) -> dict:
        now = time.time()
        with self._tx() as conn:
            return self._insert(conn, "users", {
                "id": new_id(), "org_id": org_id, "email": email, "name": name, "role": role, "password_hash": password_hash,
                "google_sub": google_sub, "verified_at": now if verified else None, "must_verify": must_verify and not verified, "platform_admin": platform_admin,
                "created_at": now})

    def get_user(self, uid: str) -> dict | None:
        return self._one("SELECT * FROM users WHERE id = %s", (uid,))

    def get_user_by_email(self, email: str) -> dict | None:
        return self._one("SELECT * FROM users WHERE email = %s", (email,))

    def get_user_by_google(self, sub: str) -> dict | None:
        return self._one("SELECT * FROM users WHERE google_sub = %s", (sub,))

    def count_users(self) -> int:
        return self._one("SELECT COUNT(*) AS n FROM users")["n"]               # type: ignore[index]

    def update_user(self, uid: str, **fields: Any) -> dict | None:
        with self._tx() as conn:
            return self._update(conn, "users", fields, {"id": uid})

    # ── sign-in sessions ───────────────────────────────────────────────────
    def add_auth_session(self, user: dict, refresh_hash: str, expires_at: float, ip: str, agent: str) -> dict:
        now = time.time()
        with self._tx() as conn:
            conn.execute("DELETE FROM auth_sessions WHERE expires_at <= %s", (now,))
            conn.execute("UPDATE users SET last_login = %s WHERE id = %s", (now, user["id"]))
            return self._insert(conn, "auth_sessions", {
                "id": uuid.uuid4().hex, "org_id": user["org_id"], "user_id": user["id"], "refresh_hash": refresh_hash,
                "rotated_at": now, "created_at": now, "last_seen": now, "expires_at": expires_at, "ip": ip, "agent": agent})

    def session_user(self, session_id: str, now: float) -> dict | None:
        """The account behind a session that still exists, read fresh so a changed role counts at once."""
        return self._one("SELECT u.*, s.id AS session_id, s.last_seen, s.created_at AS session_started FROM auth_sessions s JOIN users u ON u.id = s.user_id "
                         "WHERE s.id = %s AND s.expires_at > %s AND NOT u.disabled", (session_id, now))

    def rotate_session(self, session_id: str, presented: str, replacement: str, now: float, grace: float) -> str:
        """Exchange a refresh secret. Returns "rotated", "recent" (another tab was a moment faster), "stolen" (a
        secret that was already replaced: the session is ended) or "unknown"."""
        with self._tx() as conn:
            row = conn.execute("SELECT * FROM auth_sessions WHERE id = %s AND expires_at > %s FOR UPDATE", (session_id, now)).fetchone()
            if row is None:
                return "unknown"
            if row["refresh_hash"] == presented:
                conn.execute("UPDATE auth_sessions SET refresh_hash = %s, previous_hash = %s, rotated_at = %s, last_seen = %s "
                             "WHERE id = %s", (replacement, presented, now, now, session_id))
                return "rotated"
            if row["previous_hash"] == presented and now - row["rotated_at"] <= grace:
                return "recent"
            conn.execute("DELETE FROM auth_sessions WHERE id = %s", (session_id,))
            return "stolen"

    def touch_session(self, session_id: str, now: float) -> None:
        self._run("UPDATE auth_sessions SET last_seen = %s WHERE id = %s", (now, session_id))

    def list_auth_sessions(self, uid: str) -> list[dict]:
        return self._all("SELECT id, created_at, last_seen, ip, agent FROM auth_sessions WHERE user_id = %s AND expires_at > %s "
                         "ORDER BY last_seen DESC", (uid, time.time()))

    def end_sessions(self, uid: str, only: str = "", keep: str = "") -> int:
        return self._run("DELETE FROM auth_sessions WHERE user_id = %s AND (%s = '' OR id = %s) AND id <> %s",
                         (uid, only, only, keep))

    # ── single-use links ───────────────────────────────────────────────────
    def add_auth_token(self, token_hash: str, org_id: str | None, purpose: str, expires_at: float, user_id: str | None = None,
                       data: dict | None = None) -> None:
        with self._tx() as conn:
            if user_id:       # a newer link replaces the ones before it
                conn.execute("DELETE FROM auth_tokens WHERE user_id = %s AND purpose = %s", (user_id, purpose))
            conn.execute("INSERT INTO auth_tokens (hash, org_id, user_id, purpose, data, created_at, expires_at) "
                         "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                         (token_hash, org_id, user_id, purpose, Jsonb(data or {}), time.time(), expires_at))

    def peek_auth_token(self, token_hash: str, purpose: str) -> dict | None:
        return self._one("SELECT * FROM auth_tokens WHERE hash = %s AND purpose = %s AND expires_at > %s",
                         (token_hash, purpose, time.time()))

    def take_auth_token(self, token_hash: str, purpose: str) -> dict | None:
        """Use a link up. Of two simultaneous uses exactly one gets the row."""
        return self._one("DELETE FROM auth_tokens WHERE hash = %s AND purpose = %s AND expires_at > %s RETURNING *",
                         (token_hash, purpose, time.time()))

    def invite_for(self, email: str) -> dict | None:
        return self._one("SELECT * FROM auth_tokens WHERE purpose = 'invite' AND data->>'email' = %s AND expires_at > %s "
                         "ORDER BY created_at DESC LIMIT 1", (email, time.time()))

    # ── settings of the installation ───────────────────────────────────────
    def get_setting(self, name: str) -> dict:
        return self._one("SELECT value, secret_enc FROM platform_settings WHERE name = %s", (name,)) or {"value": {}, "secret_enc": ""}

    def set_setting(self, name: str, value: dict, secret_enc: str = "") -> None:
        self._run("INSERT INTO platform_settings (name, value, secret_enc) VALUES (%s, %s, %s) "
                  "ON CONFLICT (name) DO UPDATE SET value = excluded.value, secret_enc = excluded.secret_enc",
                  (name, Jsonb(value), secret_enc))

    # ── schedules, across organisations ────────────────────────────────────
    def due_schedules(self, now: float, next_run, limit: int = 10) -> list[dict]:
        """Claim the schedules whose time has come. The next time is set in the same transaction, before anything
        runs: a task is started at most once per appointment, also with several engines or a crash in between."""
        with self._tx() as conn:
            rows = conn.execute("SELECT * FROM schedules WHERE enabled AND next_run <= %s ORDER BY next_run LIMIT %s "
                                "FOR UPDATE SKIP LOCKED", (now, limit)).fetchall()
            for row in rows:
                following = next_run(row, now)
                conn.execute("UPDATE schedules SET next_run = %s, enabled = %s WHERE id = %s",
                             (following, following is not None, row["id"]))
            return rows

    def interrupt_runs(self) -> int:
        return self._run("UPDATE schedule_runs SET status = 'interrupted', error = 'The engine was stopped during this run', "
                         "finished_at = %s WHERE status = 'running'", (time.time(),))

    # ── retention ──────────────────────────────────────────────────────────
    def prune(self, now: float | None = None) -> dict:
        """Drop what is no longer needed, as each organisation has set it (see RETENTION)."""
        now = now or time.time()
        counts = {"sessions": self._run("DELETE FROM auth_sessions WHERE expires_at <= %s", (now,)),
                  "links": self._run("DELETE FROM auth_tokens WHERE expires_at <= %s", (now,)),
                  "tool_outputs": 0, "chats": 0, "audit": 0, "runs": 0}
        for org in self.list_orgs():
            keep = {**RETENTION, **(org["settings"].get("retention") or {})}
            db = self.org(org["id"])
            if keep["tool_output_days"]:
                counts["tool_outputs"] += db.trim_tool_outputs(now - keep["tool_output_days"] * 86400)
            with db._tx() as conn:
                if keep["chat_days"]:
                    counts["chats"] += conn.execute("DELETE FROM chats WHERE updated_at < %s",
                                                    (now - keep["chat_days"] * 86400,)).rowcount
                if keep["audit_days"]:
                    conn.execute("SELECT set_config('app.retention', 'on', true)")
                    counts["audit"] += conn.execute("DELETE FROM audit WHERE ts < %s", (now - keep["audit_days"] * 86400,)).rowcount
                counts["runs"] += conn.execute(
                    "DELETE FROM schedule_runs WHERE id IN (SELECT id FROM (SELECT id, ROW_NUMBER() OVER "
                    "(PARTITION BY schedule_id ORDER BY started_at DESC) AS n FROM schedule_runs) r WHERE n > %s)",
                    (keep["runs"],)).rowcount
                # The chat of a scheduled run goes with its run, unless somebody went on talking in it.
                counts["chats"] += conn.execute("DELETE FROM chats c WHERE kind = 'schedule' AND updated_at < %s AND NOT EXISTS "
                                                "(SELECT 1 FROM schedule_runs r WHERE r.chat_id = c.id)", (now - 30 * 86400,)).rowcount
        return counts


class OrgDatabase(_Scoped):
    """Everything that belongs to one organisation. The scope is fixed when the object is made."""

    org_id: str

    def info(self) -> dict:
        return self._one("SELECT * FROM orgs WHERE id = %s", (self.org_id,)) or {}

    # ── chats and messages ─────────────────────────────────────────────────
    def create_session(self, title: str = "New chat", user_id: str | None = None, kind: str = "chat") -> dict:
        now = time.time()
        with self._tx() as conn:
            return self._insert(conn, "chats", {"id": new_id(), "org_id": self.org_id, "user_id": user_id, "title": title,
                                                "kind": kind, "created_at": now, "updated_at": now})

    def list_sessions(self, user_id: str | None = None) -> list[dict]:
        """The chats a person sees: their own and those shared with the organisation. None lists all."""
        return self._all("SELECT id, title, kind, user_id, created_at, updated_at FROM chats "
                         "WHERE %s::text IS NULL OR user_id IS NULL OR user_id = %s ORDER BY updated_at DESC LIMIT 500",
                         (user_id, user_id))

    def get_session(self, sid: str) -> dict | None:
        return self._one("SELECT * FROM chats WHERE id = %s", (sid,))

    def rename_session(self, sid: str, title: str) -> None:
        self._run("UPDATE chats SET title = %s WHERE id = %s", (title[:120].replace("\x00", ""), sid))

    def delete_session(self, sid: str) -> None:
        self._run("DELETE FROM chats WHERE id = %s", (sid,))

    def add_messages(self, sid: str, messages: list[dict]) -> list[int]:
        """Append messages atomically so a tool call is never stored without its result. Returns their ids."""
        now, ids = time.time(), []
        with self._tx() as conn:
            for m in messages:
                body = {k: v for k, v in m.items() if k not in STORED_APART}
                ids.append(conn.execute("INSERT INTO messages (org_id, chat_id, role, body, created_at) VALUES (%s, %s, %s, %s, %s) "
                                        "RETURNING id", (self.org_id, sid, m["role"], Json(body, dumps=_dumps), now)).fetchone()["id"])
            conn.execute("UPDATE chats SET updated_at = %s WHERE id = %s", (now, sid))
        return ids

    def get_messages(self, sid: str) -> list[dict]:
        rows = self._all("SELECT id, body, created_at FROM messages WHERE chat_id = %s ORDER BY id", (sid,))
        return [{**r["body"], "created_at": r["created_at"], "mid": r["id"]} for r in rows]

    def message_role(self, sid: str, mid: int) -> str | None:
        row = self._one("SELECT role FROM messages WHERE chat_id = %s AND id = %s", (sid, mid))
        return row["role"] if row else None

    def truncate_messages(self, sid: str, mid: int) -> int:
        """Remove message `mid` and everything after it, with the suggestions that belonged to the removed answer
        and a summary that covers removed messages. Returns how many messages went."""
        with self._tx() as conn:
            removed = conn.execute("DELETE FROM messages WHERE chat_id = %s AND id >= %s", (sid, mid)).rowcount
            conn.execute("UPDATE chats SET suggestions = NULL WHERE id = %s", (sid,))
            conn.execute("UPDATE chats SET summary = '', summary_upto = 0, compacted_at = 0 WHERE id = %s AND summary_upto >= %s",
                         (sid, mid))
        return removed

    def set_summary(self, sid: str, summary: str, upto: int, newest: int) -> None:
        self._run("UPDATE chats SET summary = %s, summary_upto = %s, compacted_at = %s WHERE id = %s",
                  (summary.replace("\x00", ""), upto, newest, sid))

    def set_suggestions(self, sid: str, at: int, items: list[str]) -> None:
        self._run("UPDATE chats SET suggestions = %s WHERE id = %s", (Jsonb({"at": at, "items": items}), sid))

    def get_suggestions(self, sid: str) -> tuple[int, list[str]] | None:
        row = self._one("SELECT suggestions FROM chats WHERE id = %s", (sid,))
        stored = row and row["suggestions"]
        return (stored["at"], stored["items"]) if stored else None

    def trim_tool_outputs(self, before: float) -> int:
        """Cut old tool results down to their first lines and drop provider-native copies of old replies. The
        conversation itself (questions, answers, which commands ran) stays."""
        changed = 0
        with self._tx() as conn:
            rows = conn.execute("SELECT id, body FROM messages WHERE created_at < %s AND (body->>'trimmed') IS NULL "
                                "AND (role = 'tool' OR (body->'raw') IS NOT NULL) ORDER BY id LIMIT 5000", (before,)).fetchall()
            for row in rows:
                body = {k: v for k, v in row["body"].items() if k != "raw"}
                if body["role"] == "tool":
                    text = body.get("content") or ""
                    if len(text) > TOOL_OUTPUT_KEPT:
                        body["content"] = text[:TOOL_OUTPUT_KEPT] + f"\n… [{len(text) - TOOL_OUTPUT_KEPT} older characters removed by the retention setting]"
                    body["meta"] = {k: v for k, v in (body.get("meta") or {}).items() if k != "chart"}
                body["trimmed"] = True
                conn.execute("UPDATE messages SET body = %s WHERE id = %s", (Json(body, dumps=_dumps), row["id"]))
                changed += 1
        return changed

    # ── approvals ──────────────────────────────────────────────────────────
    def create_approval(self, session_id: str | None, title: str, risk: str, plan: dict, requested_by: str = "") -> dict:
        with self._tx() as conn:
            return self._insert(conn, "approvals", {
                "id": new_id(), "org_id": self.org_id, "session_id": session_id, "requested_by": requested_by, "status": "pending",
                "risk": risk, "title": title, "plan": Json(plan, dumps=_dumps), "created_at": time.time()})

    def get_approval(self, aid: str) -> dict | None:
        return self._one("SELECT * FROM approvals WHERE id = %s", (aid,))

    def list_approvals(self, status: str | None = None, session_id: str | None = None, limit: int = 100) -> list[dict]:
        return self._all("SELECT * FROM approvals WHERE (%(status)s::text[] IS NULL OR status = ANY(%(status)s::text[])) "
                         "AND (%(sid)s::text IS NULL OR session_id = %(sid)s) ORDER BY created_at DESC LIMIT %(limit)s",
                         {"status": status.split(",") if status else None, "sid": session_id, "limit": limit})

    def transition_approval(self, aid: str, from_status: tuple[str, ...], to_status: str, **fields: Any) -> bool:
        """Compare-and-set status change. Returns False if the approval was not in `from_status`."""
        fields = {"status": to_status, **{k: Json(v, dumps=_dumps) if k == "result" else v for k, v in fields.items()}}
        query = sql.SQL("UPDATE approvals SET {} WHERE id = %s AND status = ANY(%s)").format(
            sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(k)) for k in fields))
        return self._run(query, (*_adapt(fields).values(), aid, list(from_status))) == 1

    def interrupt_approvals(self) -> int:
        """At startup: a run that was going on when the engine stopped needs a person to look at the hosts."""
        return self._run("UPDATE approvals SET status = 'interrupted', note = 'Engine restarted while this was running; verify the "
                         "hosts manually.' WHERE status IN ('executing', 'rolling_back')")

    def save_approval_result(self, aid: str, result: dict) -> None:
        self._run("UPDATE approvals SET result = %s WHERE id = %s", (Json(result, dumps=_dumps), aid))

    # ── LLM providers ──────────────────────────────────────────────────────
    def list_providers(self) -> list[dict]:
        return self._all("SELECT * FROM llm_providers ORDER BY created_at")

    def get_provider(self, pid: str) -> dict | None:
        return self._one("SELECT * FROM llm_providers WHERE id = %s", (pid,))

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
                row = self._insert(conn, "llm_providers", {"id": new_id(), "org_id": self.org_id, "created_at": time.time(),
                                                           "is_default": first, **fields})
            return row

    def set_default_provider(self, pid: str) -> None:
        self._run("UPDATE llm_providers SET is_default = (id = %s)", (pid,))

    def delete_provider(self, pid: str) -> None:
        with self._tx() as conn:
            row = conn.execute("DELETE FROM llm_providers WHERE id = %s RETURNING is_default", (pid,)).fetchone()
            if row and row["is_default"]:
                conn.execute("UPDATE llm_providers SET is_default = TRUE WHERE id = "
                             "(SELECT id FROM llm_providers ORDER BY created_at LIMIT 1)")

    # ── reports ────────────────────────────────────────────────────────────
    def save_report(self, title: str, markdown: str, chat_id: str | None, created_by: str, hosts: list[str], kind: str = "rca") -> dict:
        with self._tx() as conn:
            return self._insert(conn, "reports", {"id": new_id(), "org_id": self.org_id, "chat_id": chat_id, "created_at": time.time(),
                                                  "created_by": created_by, "kind": kind, "title": title, "hosts": hosts, "markdown": markdown})

    def get_report(self, report_id: str) -> dict | None:
        return self._one("SELECT * FROM reports WHERE id = %s", (report_id,))

    def list_reports(self, limit: int = 100) -> list[dict]:
        return self._all("SELECT id, chat_id, created_at, created_by, kind, title, hosts FROM reports ORDER BY created_at DESC LIMIT %s", (limit,))

    # ── incident memory ────────────────────────────────────────────────────
    def save_incident(self, fields: dict, incident_id: str | None = None) -> dict:
        """Insert, or update the given fields of an existing incident, and refresh its search entry."""
        now = time.time()
        with self._tx() as conn:
            row = self._update(conn, "incidents", {**fields, "updated_at": now}, {"id": incident_id}) if incident_id else None
            if row is None:
                row = self._insert(conn, "incidents", {"id": new_id(), "org_id": self.org_id, "created_at": now, "updated_at": now, **fields})
            body = "\n".join([*(row[k] for k in INCIDENT_TEXT), " ".join(row["hosts"]), " ".join(row["tags"]), row["outcome"]])
            conn.execute("UPDATE incidents SET search = to_tsvector('english', %s) WHERE id = %s", (body, row["id"]))
        return self._incident(row)

    @staticmethod
    def _incident(row: dict | None) -> Any:
        if row:
            row.pop("search", None)
        return row

    def get_incident(self, incident_id: str) -> dict | None:
        return self._incident(self._one("SELECT * FROM incidents WHERE id = %s", (incident_id,)))

    def incident_for_approval(self, approval_id: str) -> dict | None:
        return self._incident(self._one("SELECT * FROM incidents WHERE approval_id = %s", (approval_id,)))

    def list_incidents(self, limit: int = 100) -> list[dict]:
        return [self._incident(r) for r in self._all("SELECT * FROM incidents ORDER BY updated_at DESC LIMIT %s", (limit,))]

    def search_incidents(self, words: list[str], limit: int = 10) -> list[dict]:
        """Incidents that contain any of the words, best match first."""
        wanted = " or ".join('"' + w.replace('"', " ") + '"' for w in words)
        rows = self._all("SELECT i.* FROM incidents i, websearch_to_tsquery('english', %s) q WHERE i.search @@ q "
                         "ORDER BY ts_rank(i.search, q) DESC, i.updated_at DESC LIMIT %s", (wanted, limit))
        return [self._incident(r) for r in rows]

    def count_incidents(self) -> int:
        return self._one("SELECT COUNT(*) AS n FROM incidents")["n"]           # type: ignore[index]

    def delete_incident(self, incident_id: str) -> bool:
        return self._run("DELETE FROM incidents WHERE id = %s", (incident_id,)) > 0

    # ── curated memory ─────────────────────────────────────────────────────
    def get_memory(self, user_id: str | None = None) -> str:
        row = self._one("SELECT body FROM memory WHERE user_id IS NOT DISTINCT FROM %s", (user_id,))
        return row["body"] if row else ""

    def set_memory(self, body: str, user_id: str | None = None) -> None:
        self._run("INSERT INTO memory (org_id, user_id, body, updated_at) VALUES (%s, %s, %s, %s) "
                  "ON CONFLICT (org_id, user_id) DO UPDATE SET body = excluded.body, updated_at = excluded.updated_at",
                  (self.org_id, user_id, body.replace("\x00", ""), time.time()))

    # ── connections ────────────────────────────────────────────────────────
    def _upsert_named(self, table: str, name: str, fields: dict) -> None:
        with self._tx() as conn:
            if self._update(conn, table, fields, {"name": name}) is None:
                self._insert(conn, table, {"org_id": self.org_id, "name": name, "created_at": time.time(), **fields})

    def save_host(self, name: str, fields: dict) -> None:
        self._upsert_named("hosts", name, fields)

    def get_host(self, name: str) -> dict | None:
        return self._one("SELECT * FROM hosts WHERE name = %s", (name,))

    def list_hosts(self) -> list[dict]:
        return self._all("SELECT * FROM hosts ORDER BY name")

    def delete_host(self, name: str) -> bool:
        return self._run("DELETE FROM hosts WHERE name = %s", (name,)) > 0

    def save_mcp_server(self, name: str, fields: dict) -> None:
        self._upsert_named("mcp_servers", name, fields)

    def get_mcp_server(self, name: str) -> dict | None:
        return self._one("SELECT * FROM mcp_servers WHERE name = %s", (name,))

    def list_mcp_servers(self) -> list[dict]:
        return self._all("SELECT * FROM mcp_servers ORDER BY name")

    def delete_mcp_server(self, name: str) -> bool:
        return self._run("DELETE FROM mcp_servers WHERE name = %s", (name,)) > 0

    def get_secret(self, name: str) -> dict | None:
        return self._one("SELECT value_enc, public FROM org_secrets WHERE name = %s", (name,))

    def add_secret(self, name: str, value_enc: str, public: str = "") -> dict:
        """Store a secret unless there is one already, and return the one that is stored."""
        self._run("INSERT INTO org_secrets (org_id, name, value_enc, public) VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
                  (self.org_id, name, value_enc, public))
        return self.get_secret(name)                                           # type: ignore[return-value]

    # ── skill usage ────────────────────────────────────────────────────────
    def touch_skill(self, name: str) -> None:
        self._run("INSERT INTO skill_usage (org_id, name, views, last_used) VALUES (%s, %s, 1, %s) "
                  "ON CONFLICT (org_id, name) DO UPDATE SET views = skill_usage.views + 1, last_used = excluded.last_used",
                  (self.org_id, name, time.time()))

    def skill_usage(self) -> dict[str, dict]:
        return {r["name"]: r for r in self._all("SELECT * FROM skill_usage")}

    def forget_skill(self, name: str) -> None:
        self._run("DELETE FROM skill_usage WHERE name = %s", (name,))

    # ── members ────────────────────────────────────────────────────────────
    def list_users(self) -> list[dict]:
        return self._all("SELECT * FROM users ORDER BY created_at")

    def get_user(self, uid: str) -> dict | None:
        return self._one("SELECT * FROM users WHERE id = %s", (uid,))

    def count_owners(self) -> int:
        return self._one("SELECT COUNT(*) AS n FROM users WHERE role = 'owner' AND NOT disabled")["n"]     # type: ignore[index]

    def delete_user(self, uid: str) -> bool:
        return self._run("DELETE FROM users WHERE id = %s", (uid,)) > 0

    def list_invites(self) -> list[dict]:
        return self._all("SELECT hash, data, created_at, expires_at FROM auth_tokens WHERE purpose = 'invite' AND expires_at > %s "
                         "ORDER BY created_at", (time.time(),))

    def delete_invite(self, token_hash: str) -> bool:
        return self._run("DELETE FROM auth_tokens WHERE purpose = 'invite' AND hash = %s", (token_hash,)) > 0

    # ── notification channels ──────────────────────────────────────────────
    def list_channels(self) -> list[dict]:
        return self._all("SELECT * FROM channels ORDER BY created_at")

    def get_channel(self, cid: str) -> dict | None:
        return self._one("SELECT * FROM channels WHERE id = %s", (cid,))

    def save_channel(self, cid: str | None, fields: dict) -> dict:
        with self._tx() as conn:
            row = self._update(conn, "channels", fields, {"id": cid}) if cid else None
            return row or self._insert(conn, "channels", {"id": new_id(), "org_id": self.org_id, "created_at": time.time(), **fields})

    def delete_channel(self, cid: str) -> bool:
        with self._tx() as conn:
            conn.execute("UPDATE schedules SET channels = channels - %s::text", (cid,))
            return conn.execute("DELETE FROM channels WHERE id = %s", (cid,)).rowcount > 0

    # ── schedules ──────────────────────────────────────────────────────────
    def list_schedules(self) -> list[dict]:
        return self._all("SELECT s.*, u.name AS owner_name, u.email AS owner_email, r.status AS last_status, r.started_at AS last_run "
                         "FROM schedules s LEFT JOIN users u ON u.id = s.owner_id LEFT JOIN LATERAL (SELECT status, started_at "
                         "FROM schedule_runs WHERE schedule_id = s.id ORDER BY started_at DESC LIMIT 1) r ON TRUE "
                         "ORDER BY s.created_at")

    def get_schedule(self, sid: str) -> dict | None:
        return self._one("SELECT * FROM schedules WHERE id = %s", (sid,))

    def save_schedule(self, sid: str | None, fields: dict) -> dict:
        with self._tx() as conn:
            row = self._update(conn, "schedules", fields, {"id": sid}) if sid else None
            return row or self._insert(conn, "schedules", {"id": new_id(), "org_id": self.org_id, "created_at": time.time(), **fields})

    def delete_schedule(self, sid: str) -> bool:
        return self._run("DELETE FROM schedules WHERE id = %s", (sid,)) > 0

    def add_run(self, schedule_id: str, trigger: str) -> dict | None:
        """Open a run, unless one of this schedule is still going."""
        with self._tx() as conn:
            conn.execute("SELECT 1 FROM schedules WHERE id = %s FOR UPDATE", (schedule_id,))
            if conn.execute("SELECT 1 FROM schedule_runs WHERE schedule_id = %s AND status = 'running'", (schedule_id,)).fetchone():
                return None
            return self._insert(conn, "schedule_runs", {"id": new_id(), "org_id": self.org_id, "schedule_id": schedule_id,
                                                        "trigger": trigger, "status": "running", "started_at": time.time()})

    def update_run(self, run_id: str, **fields: Any) -> None:
        with self._tx() as conn:
            self._update(conn, "schedule_runs", fields, {"id": run_id})

    def list_runs(self, schedule_id: str, limit: int = 20) -> list[dict]:
        return self._all("SELECT * FROM schedule_runs WHERE schedule_id = %s ORDER BY started_at DESC LIMIT %s", (schedule_id, limit))

    # ── audit ──────────────────────────────────────────────────────────────
    @staticmethod
    def _seal(previous: str, ts: float, actor: str, ip: str, action: str, detail: str) -> str:
        return hashlib.sha256("\x1f".join((previous, repr(ts), actor, ip, action, detail)).encode()).hexdigest()

    def audit(self, actor: str, action: str, detail: dict | None = None) -> None:
        """Append an entry. Each one carries a hash over itself and the entry before it, so a change or a gap made
        behind the engine's back shows up in `verify_audit`."""
        ts, text = time.time(), _dumps(detail or {})
        actor, ip = actor.replace("\x00", ""), CLIENT_IP.get()[:64]
        with self._tx() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("audit:" + self.org_id,))
            last = conn.execute("SELECT hash FROM audit ORDER BY id DESC LIMIT 1").fetchone()
            conn.execute("INSERT INTO audit (org_id, ts, actor, ip, action, detail, hash) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                         (self.org_id, ts, actor, ip, action, text,
                          self._seal(last["hash"] if last else "", ts, actor, ip, action, text)))

    def list_audit(self, limit: int = 200) -> list[dict]:
        return self._all("SELECT id, ts, actor, ip, action, detail FROM audit ORDER BY id DESC LIMIT %s", (limit,))

    def verify_audit(self) -> dict:
        """Recompute the chain. The oldest entry left by retention is the anchor and cannot itself be checked."""
        rows = self._all("SELECT id, ts, actor, ip, action, detail::text AS detail, hash FROM audit ORDER BY id")
        for before, row in zip(rows, rows[1:]):
            if self._seal(before["hash"], row["ts"], row["actor"], row["ip"], row["action"], row["detail"]) != row["hash"]:
                return {"ok": False, "entries": len(rows), "broken_at": row["id"]}
        return {"ok": True, "entries": len(rows), "broken_at": None}
