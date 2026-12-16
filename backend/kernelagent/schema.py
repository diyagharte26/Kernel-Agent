"""The SQLite schema, as numbered migrations applied in order at start.

KernelAgent keeps its state in one SQLite file (``<data dir>/state.db``) in WAL mode, the way local agents such as
Hermes do: nothing to install, nothing to run next to it, and a backup is a copy of one file.

What is *not* stored: plain-text passwords, tokens or keys (encrypted values only), the documentation index (a file
of its own that can be rebuilt), and anything that can be worked out from what is stored.

JSON columns are TEXT holding JSON; ``db.py`` encodes and decodes them.
"""
from __future__ import annotations

V1 = """
CREATE TABLE chats (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'chat' CHECK (kind IN ('chat','schedule')),
    profile TEXT NOT NULL DEFAULT '',                 -- the role profile the agent plays in this chat ('' = none)
    summary TEXT NOT NULL DEFAULT '',                 -- what the model reads in place of messages up to summary_upto
    summary_upto INTEGER NOT NULL DEFAULT 0,
    compacted_at INTEGER NOT NULL DEFAULT 0,          -- newest message when that summary was written
    suggestions TEXT,                                 -- {"at": n, "items": [...]} for the last answer
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX chats_updated ON chats (updated_at DESC);
CREATE TABLE messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    body TEXT NOT NULL,                               -- JSON: replayed to the model exactly as written
    created_at REAL NOT NULL
);
CREATE INDEX messages_chat ON messages (chat_id, id);
CREATE TABLE approvals (
    id TEXT PRIMARY KEY,
    session_id TEXT,
    requested_by TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,
    risk TEXT NOT NULL,
    title TEXT NOT NULL,
    plan TEXT NOT NULL,
    result TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL,
    decided_at REAL,
    decided_by TEXT,
    note TEXT
);
CREATE INDEX approvals_status ON approvals (status, created_at);
CREATE TABLE llm_providers (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL,
    base_url TEXT NOT NULL,
    model TEXT NOT NULL,
    api_key_enc TEXT NOT NULL DEFAULT '',
    max_tokens INTEGER,
    temperature REAL,
    context_tokens INTEGER,                           -- size of the model's context window, if known
    is_default INTEGER NOT NULL DEFAULT 0,
    fallback INTEGER NOT NULL DEFAULT 0,              -- used when the default provider fails
    created_at REAL NOT NULL
);
CREATE TABLE hosts (
    name TEXT PRIMARY KEY,
    address TEXT NOT NULL,
    "user" TEXT NOT NULL DEFAULT 'root',
    port INTEGER NOT NULL DEFAULT 22,
    auth TEXT NOT NULL DEFAULT 'engine_key',
    secret_enc TEXT NOT NULL DEFAULT '',
    key_file TEXT NOT NULL DEFAULT '',
    become INTEGER NOT NULL DEFAULT 0,
    tags TEXT NOT NULL DEFAULT '[]',
    os TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL
);
CREATE TABLE mcp_servers (
    name TEXT PRIMARY KEY,
    url TEXT NOT NULL,
    api_key_enc TEXT NOT NULL DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1,
    allow_tools TEXT NOT NULL DEFAULT '[]',
    deny_tools TEXT NOT NULL DEFAULT '[]',
    description TEXT NOT NULL DEFAULT '',
    timeout INTEGER NOT NULL DEFAULT 30,
    created_at REAL NOT NULL
);
CREATE TABLE secrets (                                -- the engine's own SSH key, encrypted
    name TEXT PRIMARY KEY,
    value_enc TEXT NOT NULL,
    public TEXT NOT NULL DEFAULT ''
);
CREATE TABLE incidents (
    id TEXT PRIMARY KEY,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    kind TEXT NOT NULL,                               -- remediation | investigation
    outcome TEXT NOT NULL,
    title TEXT NOT NULL,
    hosts TEXT NOT NULL DEFAULT '[]',
    symptom TEXT NOT NULL DEFAULT '',
    cause TEXT NOT NULL DEFAULT '',
    resolution TEXT NOT NULL DEFAULT '',
    lesson TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '[]',
    approval_id TEXT UNIQUE,
    session_id TEXT,
    source TEXT NOT NULL DEFAULT 'engine'
);
CREATE VIRTUAL TABLE incidents_fts USING fts5 (id UNINDEXED, body, tokenize = 'porter unicode61');
CREATE TABLE memory (                                 -- curated notes: about the environment, and about you
    scope TEXT PRIMARY KEY CHECK (scope IN ('environment','user')),
    body TEXT NOT NULL DEFAULT '',
    updated_at REAL NOT NULL
);
CREATE TABLE skill_usage (
    name TEXT PRIMARY KEY,
    views INTEGER NOT NULL DEFAULT 0,
    last_used REAL
);
CREATE TABLE channels (                               -- where scheduled tasks and notices are delivered
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL CHECK (kind IN ('email','teams')),
    config TEXT NOT NULL DEFAULT '{}',                -- email: {"to": [...]}
    secret_enc TEXT NOT NULL DEFAULT '',              -- teams: the webhook URL, which is itself a credential
    on_approval INTEGER NOT NULL DEFAULT 0,           -- also tell this channel when a plan waits for approval
    created_at REAL NOT NULL
);
CREATE TABLE schedules (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    profile TEXT NOT NULL DEFAULT '',                 -- the role profile the agent plays in this task
    role TEXT NOT NULL DEFAULT '',                    -- extra instructions for the part it plays
    task TEXT NOT NULL,
    run_at REAL,                                      -- once, at this moment
    cron TEXT NOT NULL DEFAULT '',                    -- or repeatedly, in `timezone`
    timezone TEXT NOT NULL DEFAULT 'UTC',
    channels TEXT NOT NULL DEFAULT '[]',
    notify TEXT NOT NULL DEFAULT 'always' CHECK (notify IN ('always','findings')),
    enabled INTEGER NOT NULL DEFAULT 1,
    next_run REAL,
    created_at REAL NOT NULL
);
CREATE INDEX schedules_due ON schedules (next_run) WHERE enabled;
CREATE TABLE schedule_runs (
    id TEXT PRIMARY KEY,
    schedule_id TEXT NOT NULL REFERENCES schedules(id) ON DELETE CASCADE,
    chat_id TEXT,
    trigger TEXT NOT NULL,                            -- time | manual
    status TEXT NOT NULL,                             -- running | done | nothing | failed | refused | interrupted
    summary TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT '',
    delivered TEXT NOT NULL DEFAULT '[]',
    started_at REAL NOT NULL,
    finished_at REAL
);
CREATE INDEX schedule_runs_schedule ON schedule_runs (schedule_id, started_at DESC);
CREATE TABLE audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    actor TEXT NOT NULL,
    ip TEXT NOT NULL DEFAULT '',
    action TEXT NOT NULL,
    detail TEXT NOT NULL,
    hash TEXT NOT NULL                                -- over this entry and the hash before it
);
CREATE TABLE settings (                               -- small preferences: mail server, retention, UI theme
    name TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT '{}',
    secret_enc TEXT NOT NULL DEFAULT ''
);
CREATE TABLE reports (                                -- reports the agent writes (root cause analyses)
    id TEXT PRIMARY KEY,
    chat_id TEXT REFERENCES chats(id) ON DELETE CASCADE,
    created_at REAL NOT NULL,
    created_by TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'rca',
    title TEXT NOT NULL,
    hosts TEXT NOT NULL DEFAULT '[]',
    markdown TEXT NOT NULL
);
CREATE INDEX reports_created ON reports (created_at DESC);
CREATE TRIGGER audit_append_only BEFORE UPDATE ON audit BEGIN SELECT RAISE(ABORT, 'the audit log is append-only'); END;
"""

MIGRATIONS = [V1]
