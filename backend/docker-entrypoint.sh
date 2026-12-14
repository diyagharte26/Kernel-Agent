#!/bin/sh
# Entrypoint of the container image.
#   serve (default)   wait for PostgreSQL, start the engine, build the documentation index on first start
#   ingest            (re)build the documentation index and exit
#   anything else     is run as given, e.g. `syspilot open` or `python -m engine.kb status`
set -eu

# A secret can be handed over as a file: NAME_FILE=/run/secrets/x sets NAME.
for name in PGPASSWORD ENGINE_DATABASE_URL ENGINE_SECRET_KEY ENGINE_API_TOKEN; do
  eval "file=\${${name}_FILE:-}"
  if [ -n "$file" ]; then
    [ -r "$file" ] || { echo "The engine cannot start: ${name}_FILE=$file cannot be read" >&2; exit 1; }
    export "$name=$(cat "$file")"
  fi
done

wait_for_db() {
  [ -n "${ENGINE_DATABASE_URL:-}" ] || return 0        # the engine says what is missing
  python - <<'PY'
import os, sys, time
import psycopg
deadline = time.monotonic() + int(os.environ.get("ENGINE_DB_WAIT", "90"))
while True:
    try:
        psycopg.connect(os.environ["ENGINE_DATABASE_URL"], connect_timeout=3).close()
        break
    except psycopg.OperationalError as exc:
        if time.monotonic() > deadline:
            sys.exit(f"The engine cannot start: PostgreSQL did not answer in time ({str(exc).strip().splitlines()[-1]})")
        time.sleep(2)
PY
}

case "${1:-serve}" in
  serve)
    wait_for_db
    # The index is a download of the SUSE guides (a few minutes). It is built next to the running engine, so the
    # engine is up at once and search fills in; without access to documentation.suse.com it stays empty.
    if [ "${ENGINE_KB_INGEST:-auto}" = "auto" ] && [ ! -s "$ENGINE_DATA_DIR/kb.ready" ]; then
      ( sleep 10
        if python -W ignore -m engine.kb ingest > "$ENGINE_DATA_DIR/kb-ingest.log" 2>&1; then
          date -u +%FT%TZ > "$ENGINE_DATA_DIR/kb.ready"
        else
          echo "Documentation index: not built, see $ENGINE_DATA_DIR/kb-ingest.log (retry: docker-entrypoint.sh ingest)" >&2
        fi ) &
    fi
    exec python -W ignore -m engine ;;
  ingest)
    shift
    python -W ignore -m engine.kb ingest "$@"
    date -u +%FT%TZ > "$ENGINE_DATA_DIR/kb.ready" ;;
  *) exec "$@" ;;
esac
