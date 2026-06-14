#!/usr/bin/env bash
set -euo pipefail

ENV_FILE="${ENV_FILE:-/etc/relay-station/relay-station.env}"
if [[ -f "${ENV_FILE}" ]]; then
  set -a
  # shellcheck disable=SC1090
  . "${ENV_FILE}"
  set +a
fi

HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8000}"
LOG_FILE="${LOG_FILE:-/var/log/relay-station/healthcheck.log}"
URL="http://${HOST}:${PORT}/healthz"

mkdir -p "$(dirname "${LOG_FILE}")"

if curl -fsS --max-time 10 "${URL}" >/dev/null; then
  echo "$(date -Is) ok ${URL}" >> "${LOG_FILE}"
  exit 0
fi

echo "$(date -Is) failed ${URL}" >> "${LOG_FILE}"
exit 1
