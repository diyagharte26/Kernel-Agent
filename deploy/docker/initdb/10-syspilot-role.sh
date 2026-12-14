#!/bin/sh
# Runs once, when PostgreSQL creates its data directory: the role and the database of the engine.
#
# The engine's role owns its database but is neither a superuser nor allowed to bypass row level security: the
# policies that keep organisations apart bind the engine itself, and it refuses to start with a role they do not bind.
# The password is read by psql from the environment, so it never appears in a process list.
set -eu
: "${SYSPILOT_DB_PASSWORD:?SYSPILOT_DB_PASSWORD is not set}"
export SYSPILOT_DB_USER="${SYSPILOT_DB_USER:-syspilot}" SYSPILOT_DB_NAME="${SYSPILOT_DB_NAME:-syspilot}"
psql -v ON_ERROR_STOP=1 -q --username "${POSTGRES_USER:-postgres}" --dbname postgres <<'SQL'
\getenv role SYSPILOT_DB_USER
\getenv db SYSPILOT_DB_NAME
\getenv pw SYSPILOT_DB_PASSWORD
CREATE ROLE :"role" LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD :'pw';
CREATE DATABASE :"db" OWNER :"role";
REVOKE ALL ON DATABASE :"db" FROM PUBLIC;
SQL
