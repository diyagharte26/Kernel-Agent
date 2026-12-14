#!/usr/bin/env bash
# Start PostgreSQL in Docker and create the engine's database and role. Safe to run again.
#
# The engine's role owns its database but is neither a superuser nor allowed to bypass row level security: the
# policies that keep organisations apart bind the engine itself, not only people with a SQL prompt.
set -euo pipefail
cd "$(dirname "$0")/../.."
umask 077
mkdir -p data
secrets=data/db.env
if [ ! -f "$secrets" ]; then
  random() { head -c 32 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 40; }
  { echo "ENGINE_DB_ADMIN_PASSWORD=$(random)"; echo "ENGINE_DB_APP_PASSWORD=$(random)"; echo "ENGINE_DB_PORT=${ENGINE_DB_PORT:-5434}"; } > "$secrets"
fi
set -a; . "./$secrets"; set +a
docker compose up -d --wait db
run() { docker exec -i syspilot-engine-db psql -v ON_ERROR_STOP=1 -qtA -U postgres "$@"; }
# The password goes in through stdin, not through the process list.
run <<SQL
SELECT 'CREATE ROLE syspilot LOGIN' WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='syspilot') \gexec
ALTER ROLE syspilot NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD '${ENGINE_DB_APP_PASSWORD}';
SELECT format('CREATE DATABASE %I OWNER syspilot', d) FROM unnest(ARRAY['syspilot','syspilot_test']) d
  WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname=d) \gexec
REVOKE ALL ON DATABASE syspilot FROM PUBLIC;
REVOKE ALL ON DATABASE syspilot_test FROM PUBLIC;
SQL
url="postgresql://syspilot:${ENGINE_DB_APP_PASSWORD}@127.0.0.1:${ENGINE_DB_PORT}/syspilot"
touch .env && chmod 600 .env
if ! grep -q '^ENGINE_DATABASE_URL=' .env; then
  printf '\n# PostgreSQL, created by ./run.sh db\nENGINE_DATABASE_URL=%s\n' "$url" >> .env
fi
echo "PostgreSQL is ready on 127.0.0.1:${ENGINE_DB_PORT}. The connection is in .env (ENGINE_DATABASE_URL)."
