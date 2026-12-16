#!/bin/bash
# Builds the Linux release of KernelAgent on SUSE Linux Enterprise 15 SP5: the program, the release archive and
# the RPM. SP5 has glibc 2.31, so the program runs on SLES 15 SP5 and newer, SLES 16, openSUSE Leap 15.5
# and newer, Tumbleweed, and any other Linux with glibc 2.31 or newer. Built on a newer system, it would not start
# on SP5.
#
# Run it in a container, from the project folder, after building the web UI (cd frontend && npm ci && npm run build):
#   docker run --rm -v "$PWD:/src" -w /src -e VERSION=v0.1.0 registry.suse.com/bci/bci-base:15.5 packaging/linux/build.sh
# The results go to release/:
#   kernelagent-<version>-linux-<arch>.tar.gz       the program folder, install.sh, systemd unit, settings file
#   kernelagent-<version>-<release>.<arch>.rpm       for zypper
# each with a .sha256 file.
set -euo pipefail

VERSION="${VERSION:?set VERSION to the release tag, such as v0.1.0}"
cd "$(dirname "$0")/../.."
[ -f frontend/dist/index.html ] || { echo "Build the web UI first: cd frontend && npm ci && npm run build" >&2; exit 1; }

case "$(uname -m)" in
  x86_64) arch=x86_64 ;;
  aarch64) arch=arm64 ;;
  *) echo "Unsupported architecture: $(uname -m)" >&2; exit 1 ;;
esac
name="kernelagent-${VERSION}-linux-${arch}"
# RPM versions can't contain "-": v0.2.0-rc1 becomes 0.2.0~rc1, which sorts before 0.2.0.
rpm_version="$(printf '%s' "${VERSION#v}" | tr '-' '~')"
out="$PWD/release"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

echo "==> Build tools"
zypper -n --quiet install --no-recommends python311 python311-pip binutils rpm-build systemd-rpm-macros sysuser-tools \
  tar gzip >/dev/null

echo "==> Program"
# A folder, not one file: nothing is unpacked at start, so it runs on hosts that mount /tmp noexec.
python3.11 -m venv "$work/venv"
"$work/venv/bin/pip" install --quiet --disable-pip-version-check -r backend/requirements.txt pyinstaller
KERNELAGENT_ONEDIR=1 "$work/venv/bin/pyinstaller" packaging/kernelagent.spec --noconfirm --log-level WARN \
  --distpath "$work/dist" --workpath "$work/build"
KERNELAGENT_HOME="$work/home" "$work/dist/kernelagent/kernelagent" --version
KERNELAGENT_HOME="$work/home" "$work/dist/kernelagent/kernelagent" profiles list >/dev/null

echo "==> Release archive"
mkdir -p "$out" "$work/$name/systemd"
cp -a "$work/dist/kernelagent/." "$work/$name/"
cp README.md LICENSE packaging/linux/install.sh "$work/$name/"
cp packaging/linux/kernelagent.service packaging/linux/kernelagent.env packaging/linux/kernelagent-sysusers.conf \
  "$work/$name/systemd/"
chmod 0755 "$work/$name/kernelagent" "$work/$name/install.sh"
tar -C "$work" -czf "$out/$name.tar.gz" "$name"

echo "==> RPM"
mkdir -p "$work/rpm/SOURCES"
cp "$out/$name.tar.gz" "$work/rpm/SOURCES/"
sed "s/^Version:.*/Version:        $rpm_version/" packaging/rpm/kernelagent.spec > "$work/kernelagent.spec"
rpmbuild -bb "$work/kernelagent.spec" --quiet \
  --define "_topdir $work/rpm" --define "ka_dir $name" \
  --define "_rpmfilename %%{NAME}-%%{VERSION}-%%{RELEASE}.%%{ARCH}.rpm"
cp "$work"/rpm/RPMS/*.rpm "$out/"

echo "==> Checksums"
cd "$out"
for file in "$name.tar.gz" kernelagent-"$rpm_version"-*.rpm; do
  sha256sum "$file" > "$file.sha256"
done
# Files written in a container belong to root: give them to whoever owns the project folder.
chown "$(stat -c %u:%g ..)" ./* .
ls -l
