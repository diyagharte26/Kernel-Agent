---
name: mlm-client-management
description: Check and repair how hosts are managed by SUSE Multi-Linux Manager (formerly SUSE Manager) - server container health, whether a client's Salt minion is running and connected, pending or rejected Salt keys, clients that stopped checking in, wrong or missing software channels, and onboarding SLES, RHEL-compatible or Ubuntu clients. Use for "host X is not showing up / not updating in Multi-Linux Manager".
version: 1.0.0
license: Apache-2.0
metadata:
  kernelagent:
    category: linux
    tags: [mlm, suse-manager, salt, minion, onboarding, channels]
---
# SUSE Multi-Linux Manager: server and clients

Multi-Linux Manager 5.x runs as a container on its host and is administered with `mgradm` (lifecycle) and
`mgrctl` (commands inside the container). Clients are Salt minions; current clients use the bundled
`venv-salt-minion`, older ones the distribution's `salt-minion`. Check which one is installed before using a name.

## Diagnose

On the Multi-Linux Manager server host:

```bash
mgradm status
podman ps
df -h / /var/lib/containers
mgrctl exec -- salt-key -L
mgrctl exec -- salt-run manage.status
mgrctl exec -- salt '{minion_id}' test.ping
journalctl --since "-2h" --no-pager -p err | tail -40
```

On a client:

```bash
grep -E '^(PRETTY_NAME|VERSION_ID)=' /etc/os-release
rpm -q venv-salt-minion salt-minion
systemctl status venv-salt-minion --no-pager
journalctl -u venv-salt-minion --since "-2h" --no-pager | tail -60
cat /etc/venv-salt-minion/minion.d/susemanager.conf
venv-salt-call --local grains.get id
venv-salt-call test.ping
zypper --non-interactive lr -u
ping -c 2 {mlm_server_fqdn}
getent hosts {mlm_server_fqdn}
chronyc tracking
```

(On clients with the classic minion use `salt-minion`, `/etc/salt/minion.d/susemanager.conf` and `salt-call`.
On RHEL-compatible clients use `dnf repolist` instead of `zypper lr`.)

## Interpret

- `salt-key -L`: a client under **Unaccepted Keys** is waiting for onboarding approval; under **Rejected** or
  **Denied** it was refused or its key changed (reinstalled host with the same minion id).
- `manage.status` lists minions that are `down`: the minion service is stopped, the host is off, or it cannot
  reach the server on TCP 4505/4506.
- `venv-salt-call test.ping` on the client fails with "Minion did not return" or authentication errors: check the
  `master:` line in `susemanager.conf`, name resolution, time offset (certificates fail with skewed clocks) and
  the key state on the server.
- Repositories on a managed client should point at the Multi-Linux Manager server (`susemanager:` channels). No
  such repositories means the client is not registered or has no channels assigned; public repositories next to
  them mean it is registered twice (also against SCC).

## Remediation patterns

| Situation | Where | Step | Rollback | Verify |
|---|---|---|---|---|
| Minion service stopped | client | `systemctl enable --now venv-salt-minion` | `systemctl disable --now venv-salt-minion` | `systemctl is-active --quiet venv-salt-minion` |
| Minion hung / not reconnecting | client | `systemctl restart venv-salt-minion` | - | `venv-salt-call test.ping` |
| Key waiting, host identity confirmed by the operator | server | `mgrctl exec -- salt-key -y -a '{minion_id}'` | `mgrctl exec -- salt-key -y -d '{minion_id}'` | `mgrctl exec -- salt '{minion_id}' test.ping` |
| Key mismatch after a reinstall, operator confirms | server | `mgrctl exec -- salt-key -y -d '{minion_id}'` then the client re-sends its key | - | `mgrctl exec -- salt-key -L` |

- Accepting a Salt key gives the server root-level control of that host and lets the host receive configuration:
  only with the operator's confirmation that the minion id is the intended machine. Risk medium.
- **Onboarding a new client** (bootstrap script, activation key, channel assignment) and **patch scheduling
  through Multi-Linux Manager** are organisation processes with choices only the operator can make (activation
  key, base channel, system group). Look up the documented workflow with `kb_search` (product `mlm`:
  "client onboarding", "bootstrap script", "register clients") and present the steps; build a plan only from
  values the operator supplies.
- Patching a managed client locally with zypper/dnf is possible (the packages come from the assigned channels):
  use `sles-patching` or `multi-linux-patching`.

## Never

- Never accept or delete Salt keys in bulk (`-A`, `-D`).
- Never print `/etc/salt/pki` or minion key files.

## Documentation

- Client configuration: https://documentation.suse.com/multi-linux-manager/5.1/en/docs/client-configuration/client-config-overview.html
- Client onboarding workflow: https://documentation.suse.com/multi-linux-manager/5.1/en/docs/common-workflows/workflow-client-onboarding.html
- Troubleshooting: https://documentation.suse.com/multi-linux-manager/5.1/en/docs/administration/troubleshooting/tshoot-intro.html
