/* The built-in role profiles, as in backend/profiles/. A test keeps the two in step. */
export interface BuiltinRole { name: string; title: string; icon: string; readOnly: boolean; text: string }

export const ROLES: BuiltinRole[] = [
  { name: "rca-investigator", title: "RCA Investigator", icon: "search", readOnly: true,
    text: "Finds the root cause of an incident on a cluster, a host or a service, and writes the RCA report." },
  { name: "cluster-doctor", title: "Cluster Doctor", icon: "activity", readOnly: true,
    text: "Checks Pacemaker and HANA system replication end to end, and says whether a takeover would work now." },
  { name: "security-auditor", title: "Security Auditor", icon: "shield", readOnly: true,
    text: "Finds exposed CVEs, risky configuration and missing hardening, and reports them by severity." },
  { name: "capacity-planner", title: "Capacity Planner", icon: "gauge", readOnly: true,
    text: "Forecasts when CPU, memory or disk runs out, and what to do before it does." },
  { name: "patch-manager", title: "Patch Manager", icon: "package", readOnly: false,
    text: "Patching, live patching and CVE fixes, one host at a time, with snapshots and rollback." },
  { name: "oncall-sre", title: "On-call SRE", icon: "siren", readOnly: false,
    text: "First responder: fast triage, then a safe fix for you to approve." },
];
