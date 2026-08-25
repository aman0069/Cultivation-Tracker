#!/usr/bin/with-contenv bashio
set -e

DATABASE_FILE="$(bashio::config 'database_file')"
export CULTIVATION_DATABASE_FILE="${DATABASE_FILE:-/data/cultivation.db}"
export CULTIVATION_CONFIG_FILE="/data/config.json"
cat > "$CULTIVATION_CONFIG_FILE" <<EOF
{
  "database_file": $(bashio::config 'database_file' | jq -Rs .),
  "qr_base_url": $(bashio::config 'qr_base_url' | jq -Rs .),
  "default_operator": $(bashio::config 'default_operator' | jq -Rs .),
  "review_window_hours": $(bashio::config 'review_window_hours'),
  "temperature_entity": $(bashio::config 'temperature_entity' | jq -Rs .),
  "humidity_entity": $(bashio::config 'humidity_entity' | jq -Rs .),
  "co2_entity": $(bashio::config 'co2_entity' | jq -Rs .),
  "lux_entity": $(bashio::config 'lux_entity' | jq -Rs .),
  "light_entity": $(bashio::config 'light_entity' | jq -Rs .),
  "photoperiod_entity": $(bashio::config 'photoperiod_entity' | jq -Rs .),
  "door_entity": $(bashio::config 'door_entity' | jq -Rs .),
  "fan_entity": $(bashio::config 'fan_entity' | jq -Rs .),
  "humidifier_entity": $(bashio::config 'humidifier_entity' | jq -Rs .),
  "exhaust_entity": $(bashio::config 'exhaust_entity' | jq -Rs .)
}
EOF
mkdir -p "$(dirname "$CULTIVATION_DATABASE_FILE")"
exec python3 /app/server.py
