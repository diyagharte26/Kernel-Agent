## What and why

<!-- What does this change, and why? Link the issue: Fixes #123 -->

## How I tested it

<!-- Tests added or run, and manual checks against a test host. -->

## Checklist

- [ ] `ruff check kernelagent --select F,E9` and `python -m pytest -q` pass in `backend/`
- [ ] `npm test && npm run typecheck` pass in `frontend/` (if the UI changed), and `frontend/dist/` is rebuilt
- [ ] Docs updated (README, `docs/`) if behaviour changed
- [ ] Nothing here lets the agent change a system without approval, bypass a role profile, or expose a secret
