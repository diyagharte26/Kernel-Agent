#!/usr/bin/env bash
# Set up (first run) and start the SysPilot Engine.
#   ./run.sh            start on http://127.0.0.1:8010
#   ./run.sh db         start PostgreSQL in Docker and create the engine's database (first run)
#   ./run.sh migrate    move the data of an earlier version (data/engine.sqlite) into PostgreSQL, once
#   ./run.sh ingest     (re)build the SUSE documentation index
#   ./run.sh test       run the test suite
#   ./run.sh ui         rebuild the web UI in frontend/ into frontend/dist/ (needs Node 20+; the built UI is already there)
#   ./run.sh setup      only create the virtualenv
# The terminal client is ./syspilot (chat, approvals, skills, hosts, models).
set -euo pipefail
cd "$(dirname "$0")"
# The Python package, its tests and its requirements are in backend/; the web UI is in frontend/.
export PYTHONPATH="$PWD/backend${PYTHONPATH:+:$PYTHONPATH}"

if [ ! -x .venv/bin/python ]; then
  echo "Creating virtualenv and installing dependencies..."
  if command -v uv >/dev/null 2>&1; then
    uv venv .venv -q && uv pip install -q --python .venv/bin/python -r backend/requirements-dev.txt
  else
    python3 -m venv .venv && .venv/bin/pip install -q -r backend/requirements-dev.txt
  fi
fi

case "${1:-start}" in
  setup)  exit 0 ;;
  db)     exec backend/scripts/setup-db.sh ;;
  migrate) exec .venv/bin/python -W ignore -m engine.migrate_sqlite ;;
  ui)     cd frontend && { [ -d node_modules ] || npm install --no-audit --no-fund; } && exec npm run build ;;
  ingest) exec .venv/bin/python -W ignore -m engine.kb ingest ;;
  test)   py="$PWD/.venv/bin/python"; cd backend && exec "$py" -m pytest -q ;;
  start)
    if [ ! -f "${ENGINE_DATA_DIR:-data}/kb.sqlite" ]; then
      echo "Building the SUSE documentation index (one-time, a few minutes)..."
      .venv/bin/python -W ignore -m engine.kb ingest || echo "Indexing failed; start anyway and retry with ./run.sh ingest"
    fi
    exec .venv/bin/python -W ignore -m engine ;;
  *) echo "usage: $0 [start|db|migrate|ingest|test|ui|setup]" >&2; exit 2 ;;
esac
