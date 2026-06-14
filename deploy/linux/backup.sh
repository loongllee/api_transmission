#!/usr/bin/env bash
set -euo pipefail

ENV_FILE="${ENV_FILE:-/etc/relay-station/relay-station.env}"
if [[ -f "${ENV_FILE}" ]]; then
  set -a
  # shellcheck disable=SC1090
  . "${ENV_FILE}"
  set +a
fi

DB_PATH="${DB_PATH:-/var/lib/relay-station/relay_station.sqlite3}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/relay-station}"
LOG_FILE="${LOG_FILE:-/var/log/relay-station/backup.log}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"

mkdir -p "${BACKUP_DIR}" "$(dirname "${LOG_FILE}")"

if [[ ! -f "${DB_PATH}" ]]; then
  echo "$(date -Is) missing database: ${DB_PATH}" >> "${LOG_FILE}"
  exit 1
fi

STAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP_PATH="${BACKUP_DIR}/relay_station-${STAMP}.sqlite3"
LOCK_PATH="${BACKUP_DIR}/backup.lock"

{
  flock -n 9 || {
    echo "$(date -Is) backup already running" >> "${LOG_FILE}"
    exit 1
  }
  sqlite3 "${DB_PATH}" ".backup '${BACKUP_PATH}'"
  gzip -f "${BACKUP_PATH}"
  find "${BACKUP_DIR}" -type f -name 'relay_station-*.sqlite3.gz' -mtime "+${RETENTION_DAYS}" -delete
  echo "$(date -Is) backup created: ${BACKUP_PATH}.gz" >> "${LOG_FILE}"
} 9>"${LOCK_PATH}"
