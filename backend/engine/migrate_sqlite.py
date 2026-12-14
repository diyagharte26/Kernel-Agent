"""Move the data of an earlier version (data/engine.sqlite) into PostgreSQL: python -m engine.migrate_sqlite

Runs once, into the first organisation, in a single transaction: either everything is there afterwards or nothing
is. The SQLite file is only read. Not taken over: sign-in sessions (everybody signs in again) and the search index,
which is made anew.
"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

from psycopg.types.json import Json, Jsonb

from .config import Settings, load_settings
from .db import DEFAULT_ORG, INCIDENT_TEXT, Database, _dumps


class Refused(RuntimeError):
    pass


def migrate(old_path: Path, settings: Settings, db: Database) -> dict[str, int]:
    if not old_path.is_file():
        raise Refused(f"There is no {old_path}")
    old = sqlite3.connect(f"file:{old_path}?mode=ro", uri=True)
    old.row_factory = sqlite3.Row
    tables = {r["name"] for r in old.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}

    def rows(table: str, order: str = "rowid") -> list[dict]:
        return [dict(r) for r in old.execute(f"SELECT * FROM {table} ORDER BY {order}")] if table in tables else []

    org, counts = DEFAULT_ORG, {}
    scoped = db.org(org)
    with scoped._tx() as conn:
        for table in ("users", "chats", "audit", "llm_providers", "mcp_servers", "hosts"):
            if conn.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone():
                raise Refused(f"The PostgreSQL database already has {table}. Nothing was changed")

        def put(table: str, values: dict) -> dict:
            counts[table] = counts.get(table, 0) + 1
            return scoped._insert(conn, table, {"org_id": org, **values})

        users = rows("users", "created_at")
        for i, u in enumerate(users):
            # Everybody who had an account could do everything. The first one becomes the owner and runs the
            # installation; the others become administrators, and the owner can change that.
            put("users", {"id": u["id"], "email": u["email"], "name": u["name"], "password_hash": u["password_hash"], "google_sub": u["google_sub"],
                          "role": "owner" if i == 0 else "admin", "platform_admin": i == 0, "must_verify": False,
                          "verified_at": u["created_at"] if u["google_sub"] else None, "created_at": u["created_at"], "last_login": u["last_login"]})
        only = users[0]["id"] if len(users) == 1 else None          # with several people nobody knows whose chat it was: shared

        marks = {r["session_id"]: {"at": r["at"], "items": json.loads(r["items"])} for r in rows("session_suggestions")}
        for s in rows("sessions", "created_at"):
            mark = marks.get(s["id"])
            put("chats", {**s, "user_id": only, "suggestions": Jsonb(mark) if mark else None})
        for m in rows("messages", "id"):
            counts["messages"] = counts.get("messages", 0) + 1
            conn.execute("INSERT INTO messages (org_id, chat_id, role, body, created_at) VALUES (%s, %s, %s, %s, %s)",
                         (org, m["session_id"], m["role"], Json(json.loads(m["body"]), dumps=_dumps), m["created_at"]))
        for a in rows("approvals", "created_at"):
            put("approvals", {**a, "plan": Json(json.loads(a["plan"]), dumps=_dumps), "result": Json(json.loads(a["result"]), dumps=_dumps)})
        for p in rows("llm_providers", "created_at"):
            put("llm_providers", {**p, "is_default": bool(p["is_default"])})
        for h in rows("hosts"):
            put("hosts", {**h, "become": bool(h["become"]), "tags": json.loads(h["tags"])})
        for m in rows("mcp_servers"):
            put("mcp_servers", {**m, "enabled": bool(m["enabled"]), "allow_tools": json.loads(m["allow_tools"]), "deny_tools": json.loads(m["deny_tools"])})
        for i in rows("incidents", "created_at"):
            hosts, tags = json.loads(i["hosts"]), json.loads(i["tags"])
            put("incidents", {**i, "hosts": hosts, "tags": tags})
            body = "\n".join([*(i[k] for k in INCIDENT_TEXT), " ".join(hosts), " ".join(tags), i["outcome"]])
            conn.execute("UPDATE incidents SET search = to_tsvector('english', %s) WHERE id = %s", (body, i["id"]))
        for s in rows("skill_usage"):
            put("skill_usage", s)
        previous = ""
        for a in rows("audit", "id"):
            detail = _dumps(json.loads(a["detail"]))
            previous = scoped._seal(previous, a["ts"], a["actor"], "", a["action"], detail)
            put("audit", {"ts": a["ts"], "actor": a["actor"], "action": a["action"], "detail": detail, "hash": previous})
        notes = settings.data_dir / "MEMORY.md"
        if notes.is_file() and notes.read_text(encoding="utf-8").strip():
            put("memory", {"user_id": None, "body": notes.read_text(encoding="utf-8"), "updated_at": notes.stat().st_mtime})
    old.close()
    scoped.audit("engine", "database.migrated", {"from": old_path.name, "rows": counts})
    return counts


def main() -> None:
    settings = load_settings()
    old_path = Path(sys.argv[1]) if len(sys.argv) > 1 else settings.data_dir / "engine.sqlite"
    db = Database(settings.database_url)
    try:
        counts = migrate(old_path, settings, db)
    except Refused as exc:
        sys.exit(str(exc))
    finally:
        db.close()
    print("Moved to PostgreSQL: " + ", ".join(f"{n} {table}" for table, n in counts.items()))
    print(f"{old_path} was not changed. Keep it until you have checked the result, then delete it: it holds the old chats.")


if __name__ == "__main__":
    main()
