# Deploy on a Linux server

SAP HANA, Pacemaker clusters and SUSE Multi-Linux Manager run on Linux, and so can KernelAgent: as a systemd
service on one **admin host**, such as a jump host or a management server that can reach your machines over SSH.
The machines it manages need nothing installed.

```
   your laptop ── SSH tunnel or HTTPS ──▶  admin host                          the fleet
                                           kernelagent.service  ── SSH ──▶  SLES, SAP HANA, Pacemaker …
                                           /var/lib/kernelagent ── MCP ──▶  Trento, MLM, Prometheus, Loki
```

| | |
|---|---|
| Program | `/usr/lib/kernelagent`, run as `/usr/bin/kernelagent` (RPM); `/usr/local/lib/kernelagent` and `/usr/local/bin/kernelagent` (install script) |
| Service | `kernelagent.service`, running as the `kernelagent` system user |
| Settings | `/etc/kernelagent/kernelagent.env` |
| Data | `/var/lib/kernelagent`: database, secret key, access token, SSH key, your skills and profiles |
| Address | `http://127.0.0.1:8010` on the admin host |

## Supported systems

The Linux program is built on SUSE Linux Enterprise 15 SP5, so it needs glibc 2.31 or newer. It ships as a folder
rather than one file, so nothing is unpacked at start and it runs on hosts that mount `/tmp` noexec.

| System | Install with |
|---|---|
| SLES 15 SP5, SP6, SP7 and SLES 16, including SLES for SAP Applications | the RPM |
| openSUSE Leap 15.5 and newer, openSUSE Tumbleweed | the RPM |
| Debian 11+, Ubuntu 20.04+, RHEL 9 and rebuilds, Fedora | the install script |
| SLES 15 SP4 and older, RHEL 8 | not supported (glibc too old) |

x86_64 and arm64 (aarch64) are both built.

## Install

### SLES and openSUSE: the RPM

Download `kernelagent-<version>-0.x86_64.rpm` (or `.aarch64.rpm`) from the
[latest release](https://github.com/diyagharte2610/KernelAgent/releases/latest), then:

```bash
sha256sum -c kernelagent-*.rpm.sha256          # check the download
sudo zypper install --allow-unsigned-rpm ./kernelagent-*.rpm
sudo systemctl enable --now kernelagent
```

The release RPM isn't GPG-signed, hence `--allow-unsigned-rpm`. Instead it comes with a checksum and signed build
provenance you can check with `gh attestation verify kernelagent-*.rpm --repo diyagharte2610/KernelAgent`.
Packages from an Open Build Service repository are signed: see [A zypper repository](#a-zypper-repository).

### Other distributions: the install script

```bash
curl -fsSL https://raw.githubusercontent.com/diyagharte2610/KernelAgent/main/packaging/linux/install.sh | sudo sh
```

The script downloads the latest Linux release for your architecture, checks its SHA-256 checksum, creates the
`kernelagent` user, installs the program and the service, and starts it. It does the same from an unpacked release
archive (`sudo ./install.sh`), without downloading. Read it first if you prefer:
[packaging/linux/install.sh](../packaging/linux/install.sh).

| Option | |
|---|---|
| `--version v0.1.0` | install that release instead of the latest |
| `--no-start` | install, but don't enable or start the service |
| `--uninstall` | remove the program and the service, keep the settings and the data |

### Any distribution: the container image

```bash
docker run -d --name kernelagent --restart unless-stopped \
  -p 127.0.0.1:8010:8010 -v kernelagent-data:/data \
  ghcr.io/diyagharte2610/kernelagent:latest
docker exec kernelagent kernelagent open --no-browser
```

`podman` takes the same commands. The process runs as an unprivileged user (uid 10001) and everything it stores is in
the `/data` volume; back that up. [compose.yaml](../compose.yaml) adds a read-only filesystem, drops all capabilities
and forbids new privileges. Settings are `KERNELAGENT_*` environment variables (`-e`). Behind a reverse proxy, set
`KERNELAGENT_ALLOWED_HOSTS` and `KERNELAGENT_PUBLIC_URL` to its name. Upgrade by pulling the new image and
recreating the container; the volume stays. The rest of this page is about the RPM and the install script.

## Open the web UI

KernelAgent listens on 127.0.0.1, so only the admin host itself can reach it. Get the link with the access token:

```bash
sudo kernelagent open --no-browser
```

Then, from your laptop, open a tunnel and the link:

```bash
ssh -L 8010:127.0.0.1:8010 admin-host
```

The setup asks for a model, a host and your connectors. To let KernelAgent log in to a host, add its public key there:
`sudo kernelagent hosts key` shows the command.

## Use the command line on the admin host

Run `kernelagent` with `sudo`. The command reads `/etc/kernelagent/kernelagent.env`, finds the service's data, and
runs as the `kernelagent` user, so nothing it writes ends up owned by root:

```bash
sudo kernelagent status
sudo kernelagent chat -p cluster-doctor
sudo kernelagent hosts add hana01 10.0.0.21 --user root
```

Without `sudo`, a user who can't read `/var/lib/kernelagent` gets a message saying so.

## Settings

Edit `/etc/kernelagent/kernelagent.env`, then `sudo systemctl restart kernelagent`. The file lists the settings you
are most likely to change; [configuration.md](configuration.md) lists all of them. Every user on the host can read
this file, so don't put secrets in it: KernelAgent generates its secret key and access token itself, in
`/var/lib/kernelagent`, and keeps API keys and passwords encrypted there.

A key file for SSH must be readable by the service: put it in `/var/lib/kernelagent` (owned by `kernelagent`,
mode 0600). The service can't read home folders.

### Reach it over HTTPS

To open KernelAgent without a tunnel, put a TLS reverse proxy in front of it on the same host, and tell KernelAgent
the address people use:

```bash
# /etc/kernelagent/kernelagent.env
KERNELAGENT_PUBLIC_URL=https://kernelagent.example.com
KERNELAGENT_ALLOWED_HOSTS=kernelagent.example.com
```

Keep KernelAgent itself on 127.0.0.1 and let only the proxy reach it. Anyone with the access token controls
KernelAgent, and through it SSH access to your fleet: restrict who can reach the proxy.

## Operate it

| | |
|---|---|
| Status and logs | `systemctl status kernelagent`, `journalctl -u kernelagent -f` |
| Restart | `sudo systemctl restart kernelagent` |
| A new access token | `sudo kernelagent token rotate && sudo systemctl restart kernelagent` |
| Rebuild the SUSE documentation index | `sudo kernelagent ingest` |
| Back up | stop the service, then copy `/var/lib/kernelagent` (it holds the secret key: keep the copy private) |

### Upgrade

- **RPM:** `sudo zypper install --allow-unsigned-rpm ./kernelagent-<new version>-*.rpm`. A running service restarts
  on the new version. Your settings file is kept.
- **Install script:** run it again.

### Uninstall

- **RPM:** `sudo zypper remove kernelagent`. The data in `/var/lib/kernelagent` and the user stay.
- **Install script:** `sudo ./install.sh --uninstall`. It also keeps the data, and prints how to delete it.

## Roll it out with SUSE Multi-Linux Manager

If you manage the admin host with SUSE Multi-Linux Manager, distribute the RPM like any other package:

1. Create a custom channel, for example `kernelagent-sle15-x86_64`, and push the RPM into it:
   `mgrpush -c kernelagent-sle15-x86_64 kernelagent-*.rpm`.
2. Assign the channel to the admin host.
3. Install the package from the host's *Software* tab, a Salt state, or `zypper install kernelagent` on the host.

Install it on admin hosts only, not on every managed system: one KernelAgent reaches the fleet over SSH.

## A zypper repository

For signed packages and updates with `zypper up`, build the RPM on the
[Open Build Service](https://build.opensuse.org) from the release archive:

1. Create a package `kernelagent` in your home project, with repositories for SLE 15 SP5 (or newer) and openSUSE.
2. Upload [packaging/rpm/kernelagent.spec](../packaging/rpm/kernelagent.spec) with `Version:` set to the release,
   and the release archive `kernelagent-v<version>-linux-x86_64.tar.gz` (and `-arm64` for aarch64).
3. OBS builds the RPMs, signs the repository with your project's key, and publishes it. Hosts then use:

```bash
sudo zypper addrepo https://download.opensuse.org/repositories/home:<you>/<repository>/home:<you>.repo
sudo zypper install kernelagent
```

## Build the packages yourself

The release workflow builds the Linux packages in a SLES 15 SP5 container. To do the same locally, with Docker or
Podman:

```bash
(cd frontend && npm ci && npm run build)
docker run --rm -v "$PWD:/src" -w /src -e VERSION=v0.1.0 registry.suse.com/bci/bci-base:15.5 packaging/linux/build.sh
ls release/
```

## What the service may do

The unit runs KernelAgent with no capabilities and no way to gain privileges. The system is read-only to it apart
from its data folder, it can't see home folders, devices or other users' processes, and it may only open IPv4, IPv6
and local sockets. See `systemd-analyze security kernelagent` for the full list. The agent's limits on your fleet
are separate: they depend on the SSH user you give it. See [security.md](security.md).
