#!/usr/bin/with-contenv bashio
set -e

DATABASE_FILE="$(bashio::config 'database_file')"
export CULTIVATION_DATABASE_FILE="${DATABASE_FILE:-/data/cultivation.db}"
mkdir -p "$(dirname "$CULTIVATION_DATABASE_FILE")"
exec python3 /app/server.py
