"""The PostgreSQL schema, as numbered migrations applied in order at start.

Every table that belongs to an organisation carries its ``org_id`` and has row level security switched on and
*forced*, so it also binds the role that owns the tables. The policies compare ``org_id`` with the setting
``app.org_id``, which :class:`engine.db.OrgDatabase` sets for the length of each transaction: a query that forgets
its WHERE clause still sees one organisation. Foreign keys between such tables include ``org_id``, because
PostgreSQL checks foreign keys without row level security.

What is *not* stored: plain-text passwords, tokens or keys (hashes or encrypted values only), the documentation
index (a file that can be rebuilt), and anything that can be worked out from what is stored.
"""
from __future__ import annotations

ROLES = ("viewer", "operator", "admin", "owner")      # in ascending order of rights

V1 = """
CREATE TABLE orgs (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    private_network BOOLEAN NOT NULL DEFAULT FALSE,   -- may connect to private addresses (hosts, MCP, models)
    settings JSONB NOT NULL DEFAULT '{}',             -- retention and other small preferences
    created_at DOUBLE PRECISION NOT NULL
);
CREATE TABLE users (
    id TEXT PRIMARY KEY,
    org_id TEXT NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
    email TEXT NOT NULL UNIQUE,                       -- lower case; an address or a plain user name
    name TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL CHECK (role IN ('viewer','operator','admin','owner')),
    platform_admin BOOLEAN NOT NULL DEFAULT FALSE,    -- runs this installation: mail server, Google sign-in, organisations
    password_hash TEXT NOT NULL DEFAULT '',           -- scrypt; empty for an account that signs in with Google only
    google_sub TEXT UNIQUE,
    verified_at DOUBLE PRECISION,                     -- when the address was shown to be theirs
    must_verify BOOLEAN NOT NULL DEFAULT FALSE,       -- no sign-in with a password until then
    disabled BOOLEAN NOT NULL DEFAULT FALSE,
    preferences JSONB NOT NULL DEFAULT '{}',
    created_at DOUBLE PRECISION NOT NULL,
    last_login DOUBLE PRECISION,
    UNIQUE (org_id, id)
);
CREATE TABLE auth_sessions (                          -- one row per signed-in browser; signing out deletes it
    id TEXT PRIMARY KEY,
    org_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    refresh_hash TEXT NOT NULL,                       -- SHA-256 of the current refresh secret
    previous_hash TEXT NOT NULL DEFAULT '',           -- the one before: presented late, it reveals a stolen token
    rotated_at DOUBLE PRECISION NOT NULL,
    created_at DOUBLE PRECISION NOT NULL,
    last_seen DOUBLE PRECISION NOT NULL,
    expires_at DOUBLE PRECISION NOT NULL,
    ip TEXT NOT NULL DEFAULT '',
    agent TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (org_id, user_id) REFERENCES users(org_id, id) ON DELETE CASCADE
);
CREATE INDEX ON auth_sessions (user_id);
CREATE TABLE auth_tokens (                            -- single-use links: verification, recovery, invitation
    hash TEXT PRIMARY KEY,
    org_id TEXT REFERENCES orgs(id) ON DELETE CASCADE,       -- NULL: a registration that will found an organisation
    user_id TEXT REFERENCES users(id) ON DELETE CASCADE,
    purpose TEXT NOT NULL CHECK (purpose IN ('register','verify','reset','email','invite')),
    data JSONB NOT NULL DEFAULT '{}',
    created_at DOUBLE PRECISION NOT NULL,
    expires_at DOUBLE PRECISION NOT NULL
);
CREATE TABLE chats (
    id TEXT PRIMARY KEY,
    org_id TEXT NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
    user_id TEXT REFERENCES users(id) ON DELETE CASCADE,     -- NULL: visible to the whole organisation
    title TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'chat' CHECK (kind IN ('chat','schedule')),
    summary TEXT NOT NULL DEFAULT '',                 -- what the model reads in place of messages up to summary_upto
    summary_upto BIGINT NOT NULL DEFAULT 0,
    compacted_at BIGINT NOT NULL DEFAULT 0,           -- newest message when that summary was written
    suggestions JSONB,                                -- {"at": n, "items": [...]} for the last answer
    created_at DOUBLE PRECISION NOT NULL,
    updated_at DOUBLE PRECISION NOT NULL,
    UNIQUE (org_id, id)
);
CREATE INDEX ON chats (org_id, updated_at DESC);
CREATE TABLE messages (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    org_id TEXT NOT NULL,
    chat_id TEXT NOT NULL,
    role TEXT NOT NULL,
    body JSON NOT NULL,                               -- JSON, not JSONB: replayed to the model exactly as written
    created_at DOUBLE PRECISION NOT NULL,
    FOREIGN KEY (org_id, chat_id) REFERENCES chats(org_id, id) ON DELETE CASCADE
);
CREATE INDEX ON messages (chat_id, id);
CREATE TABLE approvals (
    id TEXT PRIMARY KEY,
    org_id TEXT NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
    session_id TEXT,
    requested_by TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,
    risk TEXT NOT NULL,
    title TEXT NOT NULL,
    plan JSON NOT NULL,
    result JSON NOT NULL DEFAULT '{}',
    created_at DOUBLE PRECISION NOT NULL,
    decided_at DOUBLE PRECISION,
    decided_by TEXT,
    note TEXT
);
CREATE INDEX ON approvals (org_id, status, created_at);
CREATE TABLE llm_providers (
    id TEXT PRIMARY KEY,
    org_id TEXT NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    base_url TEXT NOT NULL,
    model TEXT NOT NULL,
    api_key_enc TEXT NOT NULL DEFAULT '',
    max_tokens INTEGER,
    temperature DOUBLE PRECISION,
    context_tokens INTEGER,                           -- size of the model's context window, if known
    is_default BOOLEAN NOT NULL DEFAULT FALSE,
    fallback BOOLEAN NOT NULL DEFAULT FALSE,          -- used when the default provider fails
    created_at DOUBLE PRECISION NOT NULL,
    UNIQUE (org_id, name)
);
CREATE TABLE hosts (
    org_id TEXT NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    address TEXT NOT NULL,
    "user" TEXT NOT NULL DEFAULT 'root',
    port INTEGER NOT NULL DEFAULT 22,
    auth TEXT NOT NULL DEFAULT 'engine_key',
    secret_enc TEXT NOT NULL DEFAULT '',
    key_file TEXT NOT NULL DEFAULT '',
    become BOOLEAN NOT NULL DEFAULT FALSE,
    tags JSONB NOT NULL DEFAULT '[]',
    os TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    created_at DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (org_id, name)
);
CREATE TABLE mcp_servers (
    org_id TEXT NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    url TEXT NOT NULL,
    api_key_enc TEXT NOT NULL DEFAULT '',
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    allow_tools JSONB NOT NULL DEFAULT '[]',
    deny_tools JSONB NOT NULL DEFAULT '[]',
    description TEXT NOT NULL DEFAULT '',
    timeout INTEGER NOT NULL DEFAULT 30,
    created_at DOUBLE PRECISION NOT NULL,
    PRIMARY KEY (org_id, name)
);
CREATE TABLE org_secrets (                            -- the engine's SSH key for this organisation, encrypted
    org_id TEXT NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    value_enc TEXT NOT NULL,
    public TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (org_id, name)
);
CREATE TABLE incidents (
    id TEXT PRIMARY KEY,
    org_id TEXT NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
    created_at DOUBLE PRECISION NOT NULL,
    updated_at DOUBLE PRECISION NOT NULL,
    kind TEXT NOT NULL,                               -- remediation | investigation
    outcome TEXT NOT NULL,
    title TEXT NOT NULL,
    hosts JSONB NOT NULL DEFAULT '[]',
    symptom TEXT NOT NULL DEFAULT '',
    cause TEXT NOT NULL DEFAULT '',
    resolution TEXT NOT NULL DEFAULT '',
    lesson TEXT NOT NULL DEFAULT '',
    tags JSONB NOT NULL DEFAULT '[]',
    approval_id TEXT,
    session_id TEXT,
    source TEXT NOT NULL DEFAULT 'engine',
    search TSVECTOR NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX ON incidents (org_id, approval_id) WHERE approval_id IS NOT NULL;
CREATE INDEX ON incidents USING GIN (search);
CREATE TABLE memory (                                 -- curated notes: one text per organisation and one per person
    org_id TEXT NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
    user_id TEXT REFERENCES users(id) ON DELETE CASCADE,     -- NULL: facts about the environment, shared
    body TEXT NOT NULL DEFAULT '',
    updated_at DOUBLE PRECISION NOT NULL,
    UNIQUE NULLS NOT DISTINCT (org_id, user_id)
);
CREATE TABLE skill_usage (
    org_id TEXT NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    views INTEGER NOT NULL DEFAULT 0,
    last_used DOUBLE PRECISION,
    PRIMARY KEY (org_id, name)
);
CREATE TABLE channels (                               -- where scheduled tasks and notices are delivered
    id TEXT PRIMARY KEY,
    org_id TEXT NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('email','teams')),
    config JSONB NOT NULL DEFAULT '{}',               -- email: {"to": [...]}
    secret_enc TEXT NOT NULL DEFAULT '',              -- teams: the webhook URL, which is itself a credential
    on_approval BOOLEAN NOT NULL DEFAULT FALSE,       -- also tell this channel when a plan waits for approval
    created_at DOUBLE PRECISION NOT NULL,
    UNIQUE (org_id, name)
);
CREATE TABLE schedules (
    id TEXT PRIMARY KEY,
    org_id TEXT NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
    owner_id TEXT REFERENCES users(id) ON DELETE SET NULL,   -- whose rights a run has; without an owner it does not run
    name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT '',                    -- the part the agent plays in this task
    task TEXT NOT NULL,
    run_at DOUBLE PRECISION,                          -- once, at this moment
    cron TEXT NOT NULL DEFAULT '',                    -- or repeatedly, in `timezone`
    timezone TEXT NOT NULL DEFAULT 'UTC',
    channels JSONB NOT NULL DEFAULT '[]',
    notify TEXT NOT NULL DEFAULT 'always' CHECK (notify IN ('always','findings')),
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    next_run DOUBLE PRECISION,
    created_at DOUBLE PRECISION NOT NULL,
    UNIQUE (org_id, id)
);
CREATE INDEX ON schedules (next_run) WHERE enabled;
CREATE TABLE schedule_runs (
    id TEXT PRIMARY KEY,
    org_id TEXT NOT NULL,
    schedule_id TEXT NOT NULL,
    chat_id TEXT,
    trigger TEXT NOT NULL,                            -- time | manual
    status TEXT NOT NULL,                             -- running | done | nothing | failed | refused | interrupted
    summary TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT '',
    delivered JSONB NOT NULL DEFAULT '[]',
    started_at DOUBLE PRECISION NOT NULL,
    finished_at DOUBLE PRECISION,
    FOREIGN KEY (org_id, schedule_id) REFERENCES schedules(org_id, id) ON DELETE CASCADE
);
CREATE INDEX ON schedule_runs (schedule_id, started_at DESC);
CREATE TABLE audit (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    org_id TEXT NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
    ts DOUBLE PRECISION NOT NULL,
    actor TEXT NOT NULL,
    ip TEXT NOT NULL DEFAULT '',
    action TEXT NOT NULL,
    detail JSON NOT NULL,
    hash TEXT NOT NULL                                -- over this entry and the hash before it
);
CREATE INDEX ON audit (org_id, id DESC);
CREATE TABLE platform_settings (                      -- of the installation, not of an organisation
    name TEXT PRIMARY KEY,
    value JSONB NOT NULL DEFAULT '{}',
    secret_enc TEXT NOT NULL DEFAULT ''
);

CREATE FUNCTION audit_is_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' AND current_setting('app.retention', true) = 'on' THEN
        RETURN OLD;
    END IF;
    RAISE EXCEPTION 'the audit log is append-only';
END $$;
CREATE TRIGGER audit_append_only BEFORE UPDATE OR DELETE ON audit FOR EACH ROW EXECUTE FUNCTION audit_is_append_only();

DO $$
DECLARE t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY['users','auth_sessions','auth_tokens','chats','messages','approvals','llm_providers','hosts',
                             'mcp_servers','org_secrets','incidents','memory','skill_usage','channels','schedules',
                             'schedule_runs','audit'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('CREATE POLICY tenant ON %I USING (org_id = current_setting(''app.org_id'', true) '
                       'OR current_setting(''app.system'', true) = ''on'')', t);
    END LOOP;
    ALTER TABLE orgs ENABLE ROW LEVEL SECURITY;
    ALTER TABLE orgs FORCE ROW LEVEL SECURITY;
    CREATE POLICY tenant ON orgs USING (id = current_setting('app.org_id', true) OR current_setting('app.system', true) = 'on');
    ALTER TABLE platform_settings ENABLE ROW LEVEL SECURITY;
    ALTER TABLE platform_settings FORCE ROW LEVEL SECURITY;
    CREATE POLICY platform ON platform_settings USING (current_setting('app.system', true) = 'on');
END $$;
"""

# Reports the agent writes (a root cause analysis). Only the Markdown is stored: the PDF is drawn from it on download.
# A report belongs to the chat it was written in and goes when that chat is deleted.
V2 = """
CREATE TABLE reports (
    id TEXT PRIMARY KEY,
    org_id TEXT NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
    chat_id TEXT,
    created_at DOUBLE PRECISION NOT NULL,
    created_by TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'rca',
    title TEXT NOT NULL,
    hosts JSONB NOT NULL DEFAULT '[]',
    markdown TEXT NOT NULL,
    FOREIGN KEY (org_id, chat_id) REFERENCES chats(org_id, id) ON DELETE CASCADE
);
CREATE INDEX ON reports (org_id, created_at DESC);
ALTER TABLE reports ENABLE ROW LEVEL SECURITY;
ALTER TABLE reports FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant ON reports USING (org_id = current_setting('app.org_id', true)
                                       OR current_setting('app.system', true) = 'on');
"""

MIGRATIONS = [V1, V2]
