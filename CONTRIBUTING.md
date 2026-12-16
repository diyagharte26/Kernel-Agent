# Contributing to KernelAgent

Thanks for helping. Bug reports, runbooks, role profiles, connectors, fixes and docs are all welcome.

## The easiest ways to contribute

You don't need to touch the Python code for these:

- **A role profile.** Add a Markdown file to [backend/profiles/](backend/profiles/). See any of the built-in files
  for the format, or run `kernelagent profiles new NAME`. A good profile says what to deliver, how to work, and
  which runbooks to load. Only mark it `read_only: false` if the role really has to propose changes.
- **A runbook (skill).** Add `SKILL.md` under [backend/skills/](backend/skills/) in the right group (`linux/`,
  `sap/`, `reports/`). Use only read-only commands for diagnosis, and put every change in a remediation plan with
  verification and rollback. Cite the documentation the steps come from.
- **Docs.** Fixes to [docs/](docs/) and the README.

## Development setup

You need Python 3.11 or newer. For the UI you also need Node 24.

```bash
git clone https://github.com/diyagharte2610/KernelAgent.git
cd KernelAgent
./run.sh                 # virtualenv + dependencies, then starts KernelAgent on 127.0.0.1:8010
./run.sh test            # backend tests
cd frontend && npm ci && npm test && npm run typecheck
```

Set `KERNELAGENT_HOME` to a scratch folder so you don't touch your real `~/.kernelagent` while you work.

## Pull requests

1. Open an issue first for anything bigger than a small fix, so we can agree on the approach.
2. Keep each PR to one change. Add or update tests in `backend/tests/` or `frontend/src/` for behaviour changes.
3. Run the checks before you push. CI runs the same ones:
   ```bash
   cd backend && ruff check kernelagent --select F,E9 && python -m pytest -q
   cd frontend && npm test && npm run typecheck && npm run build
   ```
4. If you change `frontend/src/`, rebuild with `./run.sh ui` and commit `frontend/dist/` too. It's committed so that
   users don't need Node.
5. Describe what changed and why, and how you tested it.

## Rules that protect users

These protections are the core of KernelAgent. A PR that weakens any of them won't be merged:

- The agent never changes a system without a person approving a plan.
- Access decisions, including role profiles, read-only mode and tool permissions, are made in code. They are never
  made by what the model writes.
- Secrets are never returned by the API, shown to the model or written to logs.

## Reporting security issues

Don't open a public issue for a vulnerability. See [SECURITY.md](SECURITY.md).

## License

By contributing, you agree that your contributions are licensed under the [Apache License 2.0](LICENSE).
