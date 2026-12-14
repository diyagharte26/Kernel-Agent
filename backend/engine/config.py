"""Runtime settings, read from the environment (and an optional .env file in the project folder)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field, replace
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent   # backend/: this package, the bundled skills, config/
ROOT = BACKEND.parent                              # the project folder: .env, data/, frontend/


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader: KEY=VALUE lines, existing environment wins."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(key.strip(), value)


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: ROOT / "data")
    shared_dir: Path | None = None   # where files common to all organisations are, when data_dir is one organisation's
    inventory_path: Path = field(default_factory=lambda: BACKEND / "config" / "inventory.yaml")
    builtin_skills_dir: Path = field(default_factory=lambda: BACKEND / "skills")
    ui_dir: Path = field(default_factory=lambda: ROOT / "frontend" / "dist")
    host: str = "127.0.0.1"
    port: int = 8010
    api_token: str = ""
    secret_key: str = ""
    # Agent loop
    max_iterations: int = 30
    tool_output_chars: int = 12000
    tool_timeout: int = 1000         # seconds; safety net above the SSH and MCP timeouts
    # SSH
    ssh_connect_timeout: int = 15
    ssh_command_timeout: int = 120
    ssh_fanout: int = 10
    # HITL
    approval_ttl_hours: int = 24
    remote_backup_dir: str = "/var/lib/syspilot/backups"
    # Learning: record incidents, recall them in later chats, and let the agent write skills from experience
    auto_learn: bool = True
    review_min_tool_calls: int = 5
    # Chat: offer three follow-up questions under each answer (one small extra model call per answer)
    suggestions: bool = True
    database_url: str = ""           # postgresql://…; ./run.sh db creates one and writes it to .env
    # How the engine is reached
    public_url: str = ""             # the address people use, e.g. https://syspilot.example.com; links in mails start with it
    cors_origins: list[str] = field(default_factory=list)     # other web origins that may call the API; none by default
    trusted_proxies: str = "127.0.0.1"                        # whose X-Forwarded-For is believed
    tls_cert: str = ""
    tls_key: str = ""
    api_docs: bool = False           # serve /docs and /openapi.json
    rate_limit: int = 300            # requests per minute and caller
    # Accounts: sign in with a password or with Google, next to the engine token
    open_signup: bool = False        # anyone who verifies an address may register an organisation of their own
    google_client_id: str = ""       # OAuth client ID (type "Web application"); turns on "Continue with Google"
    google_allowed: list[str] = field(default_factory=list)   # addresses or @domains that may create an account with Google
    session_days: int = 14           # a browser that is not used for this long has to sign in again
    access_minutes: int = 15         # life of an access token; it is renewed with the rotating refresh token
    scheduler: bool = True           # run scheduled tasks in this process
    schedule_timeout: int = 1800     # seconds one scheduled run may take

    @property
    def kb_path(self) -> Path:
        return (self.shared_dir or self.data_dir) / "kb.sqlite"

    @property
    def known_hosts_path(self) -> Path:
        return self.data_dir / "known_hosts"

    @property
    def user_skills_dir(self) -> Path:
        return self.data_dir / "skills"

    @property
    def learned_skills_dir(self) -> Path:
        return self.data_dir / "skills-learned"

    def for_org(self, org_id: str) -> Settings:
        """The settings of one organisation: its skills and pinned host keys live in a folder of their own, and an
        inventory file on the server belongs to the first organisation only."""
        if org_id == "default":
            return self
        return replace(self, data_dir=self.data_dir / "orgs" / org_id, inventory_path=self.data_dir / "orgs" / org_id / "inventory.yaml",
                       shared_dir=self.shared_dir or self.data_dir)


def load_settings() -> Settings:
    _load_dotenv(ROOT / ".env")
    s = Settings()
    env = os.environ
    if env.get("ENGINE_DATA_DIR"):
        s.data_dir = Path(env["ENGINE_DATA_DIR"]).expanduser()
    if env.get("ENGINE_INVENTORY"):
        s.inventory_path = Path(env["ENGINE_INVENTORY"]).expanduser()
    if env.get("ENGINE_UI_DIR"):
        s.ui_dir = Path(env["ENGINE_UI_DIR"]).expanduser()
    s.host = env.get("ENGINE_HOST", s.host)
    s.port = _int("ENGINE_PORT", s.port)
    s.api_token = env.get("ENGINE_API_TOKEN", "")
    s.secret_key = env.get("ENGINE_SECRET_KEY", "")
    s.max_iterations = _int("ENGINE_MAX_ITERATIONS", s.max_iterations)
    s.tool_output_chars = _int("ENGINE_TOOL_OUTPUT_CHARS", s.tool_output_chars)
    s.tool_timeout = _int("ENGINE_TOOL_TIMEOUT", s.tool_timeout)
    s.ssh_connect_timeout = _int("ENGINE_SSH_CONNECT_TIMEOUT", s.ssh_connect_timeout)
    s.ssh_command_timeout = _int("ENGINE_SSH_COMMAND_TIMEOUT", s.ssh_command_timeout)
    s.ssh_fanout = _int("ENGINE_SSH_FANOUT", s.ssh_fanout)
    s.approval_ttl_hours = _int("ENGINE_APPROVAL_TTL_HOURS", s.approval_ttl_hours)
    s.remote_backup_dir = env.get("ENGINE_REMOTE_BACKUP_DIR", s.remote_backup_dir)
    s.auto_learn = env.get("ENGINE_AUTO_LEARN", "true").strip().lower() not in ("0", "false", "no", "off")
    s.suggestions = env.get("ENGINE_SUGGESTIONS", "true").strip().lower() not in ("0", "false", "no", "off")
    flag = lambda name, default: env.get(name, default).strip().lower() in ("1", "true", "yes", "on")  # noqa: E731
    s.database_url = env.get("ENGINE_DATABASE_URL", "")
    s.public_url = env.get("ENGINE_PUBLIC_URL", "").strip().rstrip("/")
    s.cors_origins = [o.strip().rstrip("/") for o in env.get("ENGINE_CORS_ORIGINS", "").split(",") if o.strip() and o.strip() != "*"]
    s.trusted_proxies = env.get("ENGINE_TRUSTED_PROXIES", s.trusted_proxies)
    s.tls_cert, s.tls_key = env.get("ENGINE_TLS_CERT", ""), env.get("ENGINE_TLS_KEY", "")
    s.api_docs, s.scheduler = flag("ENGINE_API_DOCS", "false"), flag("ENGINE_SCHEDULER", "true")
    s.rate_limit = max(30, _int("ENGINE_RATE_LIMIT", s.rate_limit))
    s.access_minutes = max(1, min(_int("ENGINE_ACCESS_MINUTES", s.access_minutes), 60))
    s.schedule_timeout = max(60, _int("ENGINE_SCHEDULE_TIMEOUT", s.schedule_timeout))
    s.open_signup = flag("ENGINE_OPEN_SIGNUP", "false")
    s.google_client_id = env.get("ENGINE_GOOGLE_CLIENT_ID", "").strip()
    s.google_allowed = [e.strip().lower() for e in env.get("ENGINE_GOOGLE_ALLOWED", "").split(",") if e.strip()]
    s.session_days = max(1, _int("ENGINE_SESSION_DAYS", s.session_days))
    s.review_min_tool_calls = _int("ENGINE_REVIEW_MIN_TOOL_CALLS", s.review_min_tool_calls)
    s.data_dir.mkdir(parents=True, exist_ok=True)
    s.user_skills_dir.mkdir(parents=True, exist_ok=True)
    return s
