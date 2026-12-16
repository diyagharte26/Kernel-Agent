---
name: rca-report
description: Run a root cause analysis and write it up as a report the operator can download as Markdown and PDF - fix the scope, build a timeline from metrics and logs, read the affected machines where a login exists, check past incidents, the matching Linux or SAP runbook and the SUSE documentation, state the cause with the evidence for it, and recommend a remediation that is applied only if the operator asks. Use whenever the operator asks for an RCA, a root cause, a post-mortem, an incident report, or "why did X happen" with a written result.
version: 1.0.0
license: Apache-2.0
metadata:
  kernelagent:
    category: reports
    tags: [rca, root-cause, post-mortem, incident, report, pdf, markdown]
---
# Root cause analysis with a written report

An RCA answers four questions, in this order: **what happened, when, why, and what prevents it from happening
again.** The report is the deliverable. It is read by people who were not in the chat, so every statement in it
needs its evidence next to it, and what could not be checked is said openly.

Work through the steps in order. Do not write the report before step 6, and do not skip a step because an earlier
one already "looks like" the answer: the first error in a log is usually a symptom.

## 1. Scope

Fix these before you gather anything. Take them from the operator's message; ask only for what is really missing.

- **Which machine, cluster or service.** Exactly the one that was named. A name that looks similar is another machine.
- **Which symptom**: the alert, the error, the outage, the failed check.
- **Which time window**, in UTC. If none was given, start with the last 24 hours and narrow it once the first
  evidence shows when it started.

## 2. Timeline from the integrations (no login needed)

The integrations watched the fleet while it happened; a login only shows the state now. Read them first, and note
each finding with its time and its source.

- **Logs** (the logs connector): select the machine with the label "MCP integrations" names for it, over the
  window, first filtered for errors, failures and warnings, then for the components the first result points at.
  Find the **earliest** line that belongs to the event, not the loudest one. Quote the lines exactly.
- **Metrics** (the metrics connector): range queries over the window, extended one hour before it, for CPU, memory,
  disk and load of the machine, and whether its targets answered (`up`). Look for what changed *before* the
  symptom.
- **Systems management**: patches, package changes, reboots and scheduled actions on the machine in and before the
  window (its event history). A change shortly before a failure is a lead to confirm or rule out.
- **SAP and cluster state** (the SAP integration), when the machine runs SAP or is a cluster node: the state of
  the cluster, its nodes and resources, the SAP systems and databases on it, and failed checks.

If a connector has no data for the machine, say so in the report; do not treat missing data as "no problem".

## 3. What is already known

- `incident_search` for the symptom and the component: an earlier incident with the same signature gives the cause
  to test first, and the report should name it.
- Load the runbook that fits the topic with `skill_view` (the Linux and SAP skills in the list) and follow its
  diagnostic order and its interpretation of the output.

## 4. On the machine (only where a login exists)

Confirm on the host what the timeline suggests, with the runbook's read-only commands: the unit's status and its
journal around the time found in step 2, the configuration in question, the live cluster or replication state.

If the machine is not connected, do not stop and do not switch to another machine. Finish the analysis with what
the integrations gave you, state in the report which checks need a login, and offer to connect the machine.

## 5. The documented behaviour

Look up the component and the error with `kb_search` and read the section with `kb_read`: what the product is
documented to do in this situation, and the supported procedure to correct it. The report cites the URLs. If the
documentation has nothing on it, say so; never invent a reference.

## 6. Conclude

- **Root cause**: the earliest condition that, had it not been there, would have prevented the event. Separate it
  from the **trigger** (what set it off at that moment) and from **contributing factors** (what made it worse or
  kept it from being caught).
- Give your **confidence** and say what it rests on:
  - *confirmed*: a command on the machine, or a log line you quote, shows the cause itself. A cause concluded from
    symptoms in the logs is *probable*;
  - *probable*: the evidence fits and nothing contradicts it, but one check is missing (name it);
  - *not determined*: say what was ruled out and what would be needed to decide.
- Test the conclusion against the timeline: does it explain every observation, and the order they came in? An
  observation it does not explain goes into the report as an open point.

## 7. Write the report

Save it with `report_save`: the complete document in Markdown, with a title that names what happened and where.
Use this structure, and leave a section out only if it truly does not apply.

```markdown
# Root cause analysis: <what happened> on <machine or service>

**Date of the event:** <UTC> · **Analysed:** <UTC> · **Scope:** <machines, cluster, service> · **Status:** <ongoing | stopped by itself | resolved by a plan applied in this chat>

## Summary
Three to five sentences for a reader who stops here: what happened, the impact, the root cause with the
confidence, and the recommended action.

## Impact
What was affected, for how long, and what was not.

## Timeline
| Time (UTC) | Source | Event |
|---|---|---|
| ... | logs / metrics / systems management / SAP integration / host | ... |

## Evidence
Numbered findings. Each one: what was looked at (the query or the command), the lines or figures that matter,
quoted exactly in a code block, and what it shows.

## Root cause
The cause, the trigger and the contributing factors, with the confidence and what it rests on.

## What was ruled out
The other explanations that were checked, and the evidence against each.

## Recommended remediation
The corrective action as steps, each with the command, how to verify it and how to undo it; the risk; whether a
restart or a maintenance window is needed. Then what prevents a recurrence (monitoring, configuration, patch).

## Open points
What could not be checked and why (no login, no data in a connector), and what would close it.

## References
The documentation URLs and the runbook used; the ids of related incidents.
```

Rules for the text: times in UTC; machine names exactly as the sources give them; no figure and no log line that
is not in a tool result of this chat; no secrets (the engine masks what it recognises, but leave them out).

## 8. After the report

- Tell the operator the conclusion in two or three sentences. Do not repeat the report in the chat.
- **Do not change anything on your own.** Ask whether you should prepare the recommended remediation. Only when
  the operator says yes, call `propose_remediation` with the steps from the report, for exactly the machines it is
  about; it then waits for their approval. If the machine is not connected, ask to connect it first with
  `request_host_access`.
- Record the finding with `incident_save` (symptom, cause, resolution, lesson), so the next investigation starts
  from it. A remediation that is applied later is recorded by the engine.

## Never

- Never present a guess as the root cause. "Probable" and "not determined" are valid results.
- Never fill a gap in the timeline with what usually happens.
- Never analyse a different machine because the named one cannot be reached.
- Never propose or apply a change as part of the analysis itself.
- Never write that something was fixed, applied or worked around unless a plan was applied in this chat.
- Never cite a link that no tool returned. The engine compares the report with what was done in the chat: it sends
  back a report that skipped the documentation or the runbook, takes out links nobody looked up, and adds its own
  record of what was queried under the report.
