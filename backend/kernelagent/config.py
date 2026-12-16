"""Runtime settings, read from the environment and an optional .env file.

Everything KernelAgent keeps lives in one folder, ``~/.kernelagent`` unless ``KERNELAGENT_HOME`` says otherwise:
the state database, the encryption key, the local token, your own skills and profiles, and the documentation index.
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

PREFIX = "KERNELAGENT_"

if getattr(sys, "frozen", False):                      # a standalone binary built with PyInstaller
    BUNDLE = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    BACKEND, ROOT = BUNDLE, BUNDLE
    UI_DIR = BUNDLE / "ui"
else:
    BACKEND = Path(__file__).resolve().parent.parent   # backend/: this package, the bundled skills and profiles
    ROOT = BACKEND.parent                              # the project folder: frontend/
    UI_DIR = ROOT / "frontend" / "dist"


# The settings of a system-wide install (the RPM, or packaging/linux/install.sh): it points every user's
# kernelagent command at the service's data folder, /var/lib/kernelagent.
SYSTEM_ENV = Path("/etc/kernelagent/kernelagent.env")


def default_home() -> Path:
    return Path(os.environ.get(f"{PREFIX}HOME") or Path.home() / ".kernelagent").expanduser()


def load_environment() -> None:
    """Settings files, in order of precedence after the environment itself: ./.env, then the system-wide file.
    The .env in the data folder comes last, in load_settings, once the data folder is known."""
    _load_dotenv(Path.cwd() / ".env")
    if os.name == "posix":
        _load_dotenv(SYSTEM_ENV)


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader: KEY=VALUE lines, existing environment wins. A file this user can't read is skipped."""
    try:
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
    except OSError:
        return
    for raw in text.splitlines():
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
        return int(os.environ.get(PREFIX + name, default))
    except ValueError:
        return default


def _flag(name: str, default: bool) -> bool:
    return os.environ.get(PREFIX + name, str(default)).strip().lower() in ("1", "true", "yes", "on")


@dataclass
class Settings:
    data_dir: Path = field(default_factory=default_home)
    inventory_path: Path | None = None              # an optional hosts file; default <data dir>/inventory.yaml
    builtin_skills_dir: Path = field(default_factory=lambda: BACKEND / "skills")
    builtin_profiles_dir: Path = field(default_factory=lambda: BACKEND / "profiles")
    ui_dir: Path = field(default_factory=lambda: UI_DIR)
    host: str = "127.0.0.1"
    port: int = 8010
    api_token: str = ""
    secret_key: str = ""
    public_url: str = ""             # the address used in links of notifications; default http://host:port
    allowed_hosts: tuple[str, ...] = ()   # extra host names requests may be addressed to (see app.allowed_hosts)
    # Agent loop
    max_iterations: int = 30
    tool_output_chars: int = 12000
    tool_timeout: int = 1000         # seconds; safety net above the SSH and MCP timeouts
    # SSH
    ssh_connect_timeout: int = 15
    ssh_command_timeout: int = 120
    ssh_fanout: int = 10
    # Approvals
    approval_ttl_hours: int = 24
    remote_backup_dir: str = "/var/lib/kernelagent/backups"
    # Learning: record incidents, recall them in later chats, and let the agent write skills from experience
    auto_learn: bool = True
    review_min_tool_calls: int = 5
    # Chat: offer three follow-up questions under each answer (one small extra model call per answer)
    suggestions: bool = True
    docs_fetch: bool = True          # docs_fetch: read allowlisted SUSE documentation pages from the web
    api_docs: bool = False           # serve /docs and /openapi.json
    rate_limit: int = 300            # requests per minute
    scheduler: bool = True           # run scheduled tasks in this process
    schedule_timeout: int = 1800     # seconds one scheduled run may take

    def __post_init__(self) -> None:
        if self.inventory_path is None:
            self.inventory_path = self.data_dir / "inventory.yaml"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "state.db"

    @property
    def kb_path(self) -> Path:
        return self.data_dir / "kb.sqlite"

    @property
    def known_hosts_path(self) -> Path:
        return self.data_dir / "known_hosts"

    @property
    def user_skills_dir(self) -> Path:
        return self.data_dir / "skills"

    @property
    def learned_skills_dir(self) -> Path:
        return self.data_dir / "skills-learned"

    @property
    def user_profiles_dir(self) -> Path:
        return self.data_dir / "profiles"

    @property
    def base_url(self) -> str:
        return self.public_url or f"http://{'127.0.0.1' if self.host in ('0.0.0.0', '::') else self.host}:{self.port}"


def load_settings() -> Settings:
    load_environment()
    _load_dotenv(default_home() / ".env")
    env = os.environ
    s = Settings(data_dir=default_home())
    if env.get(PREFIX + "INVENTORY"):
        s.inventory_path = Path(env[PREFIX + "INVENTORY"]).expanduser()
    if env.get(PREFIX + "UI_DIR"):
        s.ui_dir = Path(env[PREFIX + "UI_DIR"]).expanduser()
    s.host = env.get(PREFIX + "HOST", s.host)
    s.port = _int("PORT", s.port)
    s.api_token = env.get(PREFIX + "API_TOKEN", "")
    s.secret_key = env.get(PREFIX + "SECRET_KEY", "")
    s.public_url = env.get(PREFIX + "PUBLIC_URL", "").strip().rstrip("/")
    s.allowed_hosts = tuple(h.strip().lower() for h in env.get(PREFIX + "ALLOWED_HOSTS", "").split(",") if h.strip())
    s.max_iterations = _int("MAX_ITERATIONS", s.max_iterations)
    s.tool_output_chars = _int("TOOL_OUTPUT_CHARS", s.tool_output_chars)
    s.tool_timeout = _int("TOOL_TIMEOUT", s.tool_timeout)
    s.ssh_connect_timeout = _int("SSH_CONNECT_TIMEOUT", s.ssh_connect_timeout)
    s.ssh_command_timeout = _int("SSH_COMMAND_TIMEOUT", s.ssh_command_timeout)
    s.ssh_fanout = _int("SSH_FANOUT", s.ssh_fanout)
    s.approval_ttl_hours = _int("APPROVAL_TTL_HOURS", s.approval_ttl_hours)
    s.remote_backup_dir = env.get(PREFIX + "REMOTE_BACKUP_DIR", s.remote_backup_dir)
    s.auto_learn = _flag("AUTO_LEARN", True)
    s.suggestions = _flag("SUGGESTIONS", True)
    s.docs_fetch = _flag("DOCS_FETCH", True)
    s.api_docs, s.scheduler = _flag("API_DOCS", False), _flag("SCHEDULER", True)
    s.rate_limit = max(30, _int("RATE_LIMIT", s.rate_limit))
    s.schedule_timeout = max(60, _int("SCHEDULE_TIMEOUT", s.schedule_timeout))
    s.review_min_tool_calls = _int("REVIEW_MIN_TOOL_CALLS", s.review_min_tool_calls)
    s.data_dir.mkdir(parents=True, exist_ok=True)
    s.user_skills_dir.mkdir(parents=True, exist_ok=True)
    s.user_profiles_dir.mkdir(parents=True, exist_ok=True)
    return s
