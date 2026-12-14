#!/usr/bin/env bash
# Write .env for the Compose stack: the address people will use and two generated database passwords.
# Safe to run again: an existing .env is kept.
#   ./setup.sh syspilot.example.internal
set -euo pipefail
cd "$(dirname "$0")"
umask 077
if [ -f .env ]; then
  echo ".env exists and is kept. Start with: docker compose up -d --build"
  exit 0
fi
domain="${1:-}"
if [ -z "$domain" ]; then
  read -r -p "Name people will open in the browser (e.g. syspilot.example.internal) [localhost]: " domain
  domain="${domain:-localhost}"
fi
random() { head -c 48 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 40; }
cat > .env <<ENV
# Written by ./setup.sh. Keep this file private (mode 600) and in your backup.
SYSPILOT_DOMAIN=$domain
SYSPILOT_PUBLIC_URL=https://$domain
# Certificate: internal | /certs/tls.crt /certs/tls.key | an e-mail address for Let's Encrypt (see Caddyfile)
SYSPILOT_TLS=internal
# SYSPILOT_BIND=0.0.0.0          # address the proxy listens on
# SYSPILOT_HTTP_PORT=80
# SYSPILOT_HTTPS_PORT=443        # with another port, add it to SYSPILOT_PUBLIC_URL as well
# SYSPILOT_IMAGE=registry.example.internal/syspilot-engine:0.1.0   # an image you built and pushed, instead of building here

# PostgreSQL. The passwords are set when the database is first created; changing them here later does not change
# them in the database.
SYSPILOT_DB_ADMIN_PASSWORD=$(random)
SYSPILOT_DB_PASSWORD=$(random)

# ENGINE_KB_INGEST=off           # do not download the SUSE documentation on first start
# HTTPS_PROXY=http://proxy.example.internal:3128
# NO_PROXY=db,localhost,127.0.0.1,.example.internal
ENV
mkdir -p certs
echo "Wrote .env for https://$domain. Start with: docker compose up -d --build"
