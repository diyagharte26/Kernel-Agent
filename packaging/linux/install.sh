#!/bin/sh
# Installs KernelAgent as a systemd service on a Linux host, for distributions without the RPM: Debian, Ubuntu,
# RHEL and others with glibc 2.31 or newer. On SLES and openSUSE, install the RPM instead.
#
#   sudo ./install.sh                     from an unpacked release archive
#   curl -fsSL https://raw.githubusercontent.com/diyagharte2610/KernelAgent/main/packaging/linux/install.sh | sudo sh
#                                         downloads the latest release, checks its SHA-256, then installs it
#   sudo ./install.sh --version v0.1.0    a given release
#   sudo ./install.sh --no-start          install, but don't enable or start the service
#   sudo ./install.sh --uninstall         remove the program and the service; keeps /var/lib/kernelagent
#
# Running it again upgrades: the program is replaced and a running service restarted. Your settings in
# /etc/kernelagent/kernelagent.env and your data are kept.
set -eu

REPO="diyagharte2610/KernelAgent"
BIN=/usr/local/bin/kernelagent
LIB=/usr/local/lib/kernelagent
UNIT=/etc/systemd/system/kernelagent.service
ENV_FILE=/etc/kernelagent/kernelagent.env
SYSUSERS=/etc/sysusers.d/kernelagent.conf
DATA=/var/lib/kernelagent

version="latest"
start=yes
action=install
while [ $# -gt 0 ]; do
  case "$1" in
    --version) version="${2:?--version needs a tag, such as v0.1.0}"; shift ;;
    --no-start) start=no ;;
    --uninstall) action=uninstall ;;
    -h|--help) sed -n '2,15p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

say() { printf '\033[1m==>\033[0m %s\n' "$*"; }
die() { printf 'Error: %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || die "run this as root, for example with sudo"
[ -d /run/systemd/system ] || die "this host doesn't run systemd. Run the binary directly instead: kernelagent serve"

if [ "$action" = uninstall ]; then
  say "Removing KernelAgent"
  systemctl disable --now kernelagent.service 2>/dev/null || true
  rm -f "$UNIT" "$BIN" "$SYSUSERS"
  rm -rf "$LIB"
  systemctl daemon-reload
  echo "Kept your settings in /etc/kernelagent and your data in $DATA. To delete them as well:"
  echo "  sudo rm -rf /etc/kernelagent $DATA && sudo userdel kernelagent"
  exit 0
fi

case "$(uname -m)" in
  x86_64|amd64) arch=x86_64 ;;
  aarch64|arm64) arch=arm64 ;;
  *) die "no KernelAgent build for $(uname -m)" ;;
esac

# The release files: next to this script when it was unpacked from a release archive, otherwise downloaded.
here="$(cd "$(dirname "$0")" 2>/dev/null && pwd || true)"
if [ -n "$here" ] && [ -x "$here/kernelagent" ] && [ -d "$here/_internal" ] && [ -f "$here/systemd/kernelagent.service" ]; then
  src="$here"
else
  command -v curl >/dev/null 2>&1 || die "curl is needed to download KernelAgent"
  command -v sha256sum >/dev/null 2>&1 || die "sha256sum is needed to check the download"
  if [ "$version" = latest ]; then
    version="$(curl -fsSL "https://api.github.com/repos/$REPO/releases/latest" \
      | sed -n 's/^[[:space:]]*"tag_name":[[:space:]]*"\([^"]*\)".*/\1/p' | head -n 1)"
    [ -n "$version" ] || die "could not find the latest release of $REPO"
  fi
  name="kernelagent-$version-linux-$arch"
  tmp="$(mktemp -d)"
  trap 'rm -rf "$tmp"' EXIT
  say "Downloading $name"
  base="https://github.com/$REPO/releases/download/$version"
  curl -fsSL -o "$tmp/$name.tar.gz" "$base/$name.tar.gz"
  curl -fsSL -o "$tmp/$name.tar.gz.sha256" "$base/$name.tar.gz.sha256"
  (cd "$tmp" && sha256sum -c "$name.tar.gz.sha256" >/dev/null) || die "the download does not match its SHA-256 checksum"
  tar -xzf "$tmp/$name.tar.gz" -C "$tmp"
  src="$tmp/$name"
fi

say "Checking the program runs here"
KERNELAGENT_HOME="$(mktemp -d)" "$src/kernelagent" --version >/dev/null 2>&1 \
  || die "the program does not start on this host. It needs glibc 2.31 or newer (ldd --version)."

say "Creating the kernelagent user"
install -D -m 0644 "$src/systemd/kernelagent-sysusers.conf" "$SYSUSERS"
if command -v systemd-sysusers >/dev/null 2>&1; then
  systemd-sysusers "$SYSUSERS"
elif ! id kernelagent >/dev/null 2>&1; then
  useradd --system --home-dir "$DATA" --no-create-home --shell /usr/sbin/nologin --comment "KernelAgent service" kernelagent
fi
install -d -m 0700 -o kernelagent -g kernelagent "$DATA"

say "Installing the program in $LIB"
# Into a new folder first, then swapped in, so a running service never sees half a program.
rm -rf "$LIB.new" "$LIB.old"
mkdir -p "$LIB.new"
cp -a "$src/kernelagent" "$src/_internal" "$LIB.new/"
chmod -R u=rwX,go=rX "$LIB.new"
[ -d "$LIB" ] && mv "$LIB" "$LIB.old"
mv "$LIB.new" "$LIB"
rm -rf "$LIB.old"
ln -sfn "$LIB/kernelagent" "$BIN"

say "Installing the service"
sed "s|^ExecStart=/usr/bin/kernelagent |ExecStart=$BIN |" "$src/systemd/kernelagent.service" > "$UNIT.new"
chmod 0644 "$UNIT.new"
mv -f "$UNIT.new" "$UNIT"
if [ ! -f "$ENV_FILE" ]; then
  install -D -m 0644 "$src/systemd/kernelagent.env" "$ENV_FILE"
else
  echo "Kept your settings in $ENV_FILE"
fi
systemctl daemon-reload

if [ "$start" = yes ]; then
  if systemctl is-active --quiet kernelagent.service; then
    say "Restarting the service on the new version"
    systemctl restart kernelagent.service
  else
    say "Starting the service"
    systemctl enable --now kernelagent.service
  fi
  echo
  "$BIN" --version
  echo "The link to the web UI, with the access token:  sudo kernelagent open --no-browser"
  echo "From your laptop, through an SSH tunnel:          ssh -L 8010:127.0.0.1:8010 $(hostname)"
else
  echo "Installed. Start it with:  sudo systemctl enable --now kernelagent"
fi
