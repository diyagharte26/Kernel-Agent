#!/usr/bin/env bash
# Development helper for a source checkout.
#   ./run.sh            start KernelAgent on http://127.0.0.1:8010 (same as ./kernelagent serve)
#   ./run.sh test       run the backend tests
#   ./run.sh ui         rebuild the web UI in frontend/ into frontend/dist/ (needs Node 20+; the built UI is committed)
#   ./run.sh ingest     (re)build the SUSE documentation index
#   ./run.sh binary     build the standalone binary into dist/ with PyInstaller
#   ./run.sh setup      only create the virtualenv
# State lives in ~/.kernelagent; set KERNELAGENT_HOME=./data to keep it in the checkout instead.
set -euo pipefail
cd "$(dirname "$0")"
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
  ui)     cd frontend && { [ -d node_modules ] || npm install --no-audit --no-fund; } && exec npm run build ;;
  ingest) exec .venv/bin/python -m kernelagent.cli ingest ;;
  test)   py="$PWD/.venv/bin/python"; cd backend && exec "$py" -m pytest -q ;;
  binary)
    if command -v uv >/dev/null 2>&1; then uv pip install -q --python .venv/bin/python pyinstaller; else .venv/bin/pip install -q pyinstaller; fi
    exec .venv/bin/pyinstaller packaging/kernelagent.spec --noconfirm ;;
  start)  shift || true; exec .venv/bin/python -m kernelagent.cli serve "$@" ;;
  *) echo "usage: $0 [start|test|ui|ingest|binary|setup]" >&2; exit 2 ;;
esac
