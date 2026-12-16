"""The Linux server install: the system-wide settings file, the command under sudo, and the packaging files.

The RPM and the install script put KernelAgent's settings in /etc/kernelagent/kernelagent.env and its data in
/var/lib/kernelagent, owned by the kernelagent service user. These tests check that the command finds that
install, never leaves root-owned files in it, and that the systemd unit, the RPM spec, the install script and
the settings file agree with each other and with the settings KernelAgent knows.
"""
from __future__ import annotations

import io
import os
import re
from pathlib import Path

import pytest
from rich.console import Console

from kernelagent import cli, config

ROOT = Path(__file__).resolve().parents[2]
LINUX = ROOT / "packaging" / "linux"
UNIT = (LINUX / "kernelagent.service").read_text()
ENV = (LINUX / "kernelagent.env").read_text()
SPEC = (ROOT / "packaging" / "rpm" / "kernelagent.spec").read_text()
INSTALL = (LINUX / "install.sh").read_text()
BUILD = (LINUX / "build.sh").read_text()


@pytest.fixture
def system_env(monkeypatch, tmp_path):
    """A system settings file of our own, and an environment that doesn't set what it sets."""
    path = tmp_path / "kernelagent.env"
    monkeypatch.setattr(config, "SYSTEM_ENV", path)
    monkeypatch.chdir(tmp_path)                       # no ./.env from the checkout
    for name in ("KERNELAGENT_HOME", "KERNELAGENT_PORT", "KERNELAGENT_HOST"):
        monkeypatch.delenv(name, raising=False)       # restored after the test, whatever the file sets
    return path


# ── the system-wide settings file ────────────────────────────────────────────

def test_the_system_settings_file_points_the_command_at_the_service(system_env, tmp_path):
    service = tmp_path / "var-lib-kernelagent"
    system_env.write_text(f"# the service\nKERNELAGENT_HOME={service}\nKERNELAGENT_PORT=8123\n")
    settings = config.load_settings()
    assert settings.data_dir == service
    assert settings.port == 8123


def test_the_environment_wins_over_the_system_settings_file(system_env, monkeypatch, tmp_path):
    system_env.write_text("KERNELAGENT_PORT=8123\n")
    monkeypatch.setenv("KERNELAGENT_PORT", "9000")
    monkeypatch.setenv("KERNELAGENT_HOME", str(tmp_path / "home"))
    assert config.load_settings().port == 9000


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0, reason="needs a file this user can't read")
def test_a_settings_file_this_user_cannot_read_is_skipped(system_env, monkeypatch, tmp_path):
    system_env.write_text("KERNELAGENT_PORT=8123\n")
    system_env.chmod(0)
    monkeypatch.setenv("KERNELAGENT_HOME", str(tmp_path / "home"))
    try:
        assert config.load_settings().port == 8010
    finally:
        system_env.chmod(0o600)


# ── the command under sudo ───────────────────────────────────────────────────

def test_under_sudo_the_command_becomes_the_owner_of_the_data_folder(monkeypatch, tmp_path):
    """So files it writes there stay the service's, and the service can still read them."""
    import pwd
    owner = tmp_path.stat()
    if owner.st_uid == 0:
        pytest.skip("the test folder belongs to root")
    calls: list[tuple] = []
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    monkeypatch.setattr(os, "initgroups", lambda name, gid: calls.append(("initgroups", name, gid)), raising=False)
    monkeypatch.setattr(os, "setgid", lambda gid: calls.append(("setgid", gid)))
    monkeypatch.setattr(os, "setuid", lambda uid: calls.append(("setuid", uid)))
    for name in ("HOME", "USER", "LOGNAME"):
        monkeypatch.setenv(name, "root")
    user = pwd.getpwuid(owner.st_uid)
    assert cli.act_as_owner(tmp_path) == user.pw_name
    # The groups first: once the user id is dropped, they can no longer be changed.
    assert calls == [("initgroups", user.pw_name, user.pw_gid), ("setgid", user.pw_gid), ("setuid", owner.st_uid)]
    assert os.environ["HOME"] == user.pw_dir


def test_under_sudo_a_folder_root_owns_stays_root(monkeypatch):
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    monkeypatch.setattr(os, "setuid", lambda uid: pytest.fail("must not switch user"))
    assert cli.act_as_owner(Path("/")) == ""


def test_under_sudo_a_missing_folder_changes_nothing(monkeypatch, tmp_path):
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    monkeypatch.setattr(os, "setuid", lambda uid: pytest.fail("must not switch user"))
    assert cli.act_as_owner(tmp_path / "missing") == ""


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0, reason="runs as a normal user")
def test_without_sudo_the_command_runs_as_who_started_it(tmp_path):
    assert cli.act_as_owner(tmp_path) == ""


def test_a_user_without_access_to_the_service_data_is_told_to_use_sudo(monkeypatch, tmp_path):
    monkeypatch.setenv("KERNELAGENT_HOME", str(tmp_path))

    def refused(*_args, **_kwargs):
        raise PermissionError(13, "Permission denied", "/var/lib/kernelagent/api_token")

    monkeypatch.setattr(cli, "connect", refused)
    buffer = io.StringIO()
    monkeypatch.setattr(cli, "err", Console(file=buffer, width=200, highlight=False, markup=False))
    assert cli.main(["status"]) == 1
    message = buffer.getvalue()
    assert "/var/lib/kernelagent/api_token" in message and "sudo" in message
    assert "Traceback" not in message


# ── the packaging files agree with each other ────────────────────────────────

def directives(text: str) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for line in text.splitlines():
        if "=" in line and not line.startswith(("#", "[")):
            key, _, value = line.partition("=")
            found.setdefault(key.strip(), []).append(value.strip())
    return found


def test_the_service_runs_the_installed_program_as_its_own_user_in_its_own_folder():
    unit = directives(UNIT)
    assert unit["ExecStart"] == ["/usr/bin/kernelagent serve --no-browser"]
    assert "%{_bindir}/kernelagent" in SPEC                         # the RPM puts it there
    assert "s|^ExecStart=/usr/bin/kernelagent |" in INSTALL         # the install script points it at its own copy
    assert unit["User"] == ["kernelagent"]
    assert re.search(r"^u\s+kernelagent\s", (LINUX / "kernelagent-sysusers.conf").read_text(), re.M)
    assert unit["StateDirectory"] == ["kernelagent"]
    assert "KERNELAGENT_HOME=/var/lib/kernelagent" in unit["Environment"]
    assert directives(ENV)["KERNELAGENT_HOME"] == ["/var/lib/kernelagent"]
    assert unit["EnvironmentFile"] == ["-" + str(config.SYSTEM_ENV)]


def test_the_service_is_sandboxed():
    unit = directives(UNIT)
    for key, value in {"NoNewPrivileges": "yes", "ProtectSystem": "strict", "ProtectHome": "yes", "PrivateTmp": "yes",
                       "CapabilityBoundingSet": "", "StateDirectoryMode": "0700", "UMask": "0077"}.items():
        assert unit[key] == [value], key


def test_the_linux_program_is_a_folder_so_it_runs_where_tmp_is_noexec():
    """A one-file binary unpacks its libraries into /tmp at every start, which hardened hosts mount noexec. The
    Linux packages ship the program as a folder, so nothing is unpacked."""
    assert "KERNELAGENT_ONEDIR=1" in BUILD
    assert "cp -a kernelagent _internal %{buildroot}%{_prefix}/lib/kernelagent/" in SPEC
    assert "ln -s ../lib/kernelagent/kernelagent %{buildroot}%{_bindir}/kernelagent" in SPEC
    assert 'cp -a "$src/kernelagent" "$src/_internal"' in INSTALL
    assert "AutoReqProv:    no" in SPEC                  # the bundled libraries aren't offered to other packages


def test_the_access_token_is_shown_only_at_a_terminal_never_in_a_log(monkeypatch):
    from kernelagent import __main__ as serve

    class Terminal(io.StringIO):
        def isatty(self) -> bool:
            return True

    monkeypatch.delenv("INVOCATION_ID", raising=False)
    monkeypatch.setattr("sys.stdout", Terminal())
    assert serve.shows_secrets()
    monkeypatch.setenv("INVOCATION_ID", "0123abcd")             # started by systemd: the output goes to the journal
    assert not serve.shows_secrets()
    monkeypatch.delenv("INVOCATION_ID")
    monkeypatch.setattr("sys.stdout", io.StringIO())            # sent to a file
    assert not serve.shows_secrets()


def test_the_settings_file_sets_no_secret_and_only_settings_kernelagent_reads():
    source = Path(config.__file__).read_text()
    for line in ENV.splitlines():
        match = re.match(r"^(KERNELAGENT_[A-Z_]+)=", line.lstrip("#").strip())
        if not match:
            continue
        name = match.group(1).removeprefix("KERNELAGENT_")
        assert re.search(rf'"{name}"|PREFIX \+ "{name}"|\{{PREFIX\}}{name}', source), f"{name} is not a setting"
    assert not {"KERNELAGENT_API_TOKEN", "KERNELAGENT_SECRET_KEY"} & directives(ENV).keys()


def test_the_release_archive_holds_every_file_the_rpm_installs():
    for path in re.findall(r"\bsystemd/([\w.-]+)", SPEC):
        assert (LINUX / path).is_file(), path
        assert f"packaging/linux/{path}" in BUILD or path in BUILD, f"build.sh does not put {path} in the archive"
    assert "packaging/linux/install.sh" in BUILD


def test_the_rpm_keeps_the_settings_and_makes_the_data_folder_private():
    assert "%config(noreplace) %{_sysconfdir}/kernelagent/kernelagent.env" in SPEC
    assert "%dir %attr(0700,kernelagent,kernelagent) %{_sharedstatedir}/kernelagent" in SPEC
    assert "%global debug_package %{nil}" in SPEC       # stripping would break the PyInstaller binary
