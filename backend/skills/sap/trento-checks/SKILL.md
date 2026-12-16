---
name: trento-checks
description: Use Trento to assess SAP landscape compliance - list the clusters, hosts, SAP systems and HANA databases Trento discovered, read check execution results and failing checks, verify the trento-agent on a host, and turn a failed Trento check into a documented, approved fix. Use for "what does Trento say", health overviews, and best-practice compliance questions.
version: 1.0.0
license: Apache-2.0
metadata:
  kernelagent:
    category: sap
    tags: [sap, trento, compliance, checks, best-practices]
---
# Trento checks

Trento continuously compares SAP HANA clusters, hosts and SAP systems with SUSE best practices. When the Trento
MCP server is connected, its read-only tools appear as `mcp_trento_*`. Use the ones that are actually in your
tool list; names vary with the Trento version.

## With the Trento MCP tools

1. Landscape: the `Cluster_list`, `Host_list`, `SapSystem_list` and `Database_list` tools give ids, health and
   which hosts belong together. Match Trento host names to inventory host names before running SSH commands.
2. Check results: the `Execution_*` tools return the latest check execution for a cluster or host id (the
   "group"). Report failing (`critical`) and `warning` checks with their check id and description; passing checks
   only as a count.
3. Check meaning: the `Catalog_*` tools give the catalog entry for a check id, including the remediation text.
4. Starting a new check execution changes state in Trento and is not available to you; ask the operator to start
   it in the Trento UI if results are stale.

If no `mcp_trento_*` tools are present, say that Trento is not connected and continue with direct checks on the
hosts (the other SAP skills cover what Trento checks).

## Diagnose

Agent side (any registered host):

```bash
systemctl status trento-agent --no-pager
trento-agent version
journalctl -u trento-agent --since "-2h" --no-pager | tail -60
grep -vE 'api-key|password' /etc/trento/agent.yaml
systemctl is-active node_exporter prometheus-node_exporter
```

Server side (the Trento server host; RPM/systemd installation):

```bash
systemctl status trento-web trento-wanda --no-pager
systemctl is-active postgresql rabbitmq-server prometheus
journalctl -u trento-web -u trento-wanda --since "-2h" --no-pager | grep -iE 'error|crash|refused' | tail -40
```

(For a Kubernetes-based Trento server use `kubectl get pods -A` instead.)

## Interpret

- A host missing in Trento or shown without heartbeat: agent not running, wrong `server-url`, or the agent
  cannot reach the server. The journal names which.
- A failing check is a pointer, not proof: confirm the actual value on the host with a read-only command before
  proposing anything (for example a corosync `token` check → `corosync-cmapctl -g totem.token`).
- Trento remediation text describes the target state. The way to reach it safely on a running cluster comes from
  the SUSE documentation (`kb_search`) and the matching skill (`pacemaker-cluster-triage`, `saptune-tuning`,
  `hana-system-replication`).

## Remediation patterns

- **Agent not running**: step `systemctl restart trento-agent`, verify `systemctl is-active --quiet trento-agent`,
  low risk. If it was disabled: `systemctl enable --now trento-agent`, rollback `systemctl disable --now trento-agent`.
- **Failed saptune checks**: follow `saptune-tuning`.
- **Failed cluster configuration checks** (corosync timeouts, SBD timings, resource parameters): these change
  cluster behaviour. One check per plan, back up first (`crm configure save ...`, `backup_paths:
  [/etc/corosync/corosync.conf]`), cite the best-practice guide section, and mark the plan high risk when it
  needs a corosync or pacemaker restart.

## Documentation

- Trento documentation: https://documentation.suse.com/sles-sap/trento/single-html/SLES-SAP-trento/
- `kb_search` (product `trento`): "agent installation", "checks", "MCP server".
