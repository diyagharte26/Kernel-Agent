# Security policy

KernelAgent logs in to your servers, so security reports matter a lot to us.

## Reporting a vulnerability

**Please don't open a public issue.** Report it privately through GitHub:
[Security → Report a vulnerability](https://github.com/diyagharte2610/KernelAgent/security/advisories/new).

Include:

- what an attacker can do, and what they need first (network access, the local token, a malicious MCP server, a
  crafted prompt or document, ...)
- the steps to reproduce it, and the KernelAgent version (`kernelagent --version`) and platform

You'll get an answer within a week. We'll agree on a disclosure date with you once a fix is ready.

## In scope

- A command that changes a system runs without an approved plan. This includes getting past the read-only check,
  which has known gaps listed in the README. New ways past it are still worth reporting.
- A role profile's `read_only` or `deny_tools` setting is bypassed.
- Secrets leak to the model, the API, logs or reports.
- The API is reachable without the local token, or from another website (CSRF or DNS rebinding).
- Prompt injection from command output, logs, documents or MCP results leads to any of the above.

## Supported versions

Only the latest release gets security fixes.
