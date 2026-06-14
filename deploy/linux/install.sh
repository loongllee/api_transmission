#!/usr/bin/env bash
set -euo pipefail

APP_NAME="relay-station"
APP_USER="${APP_USER:-relay-station}"
APP_GROUP="${APP_GROUP:-relay-station}"
APP_DIR="${APP_DIR:-/opt/relay-station}"
ENV_DIR="${ENV_DIR:-/etc/relay-station}"
DATA_DIR="${DATA_DIR:-/var/lib/relay-station}"
LOG_DIR="${LOG_DIR:-/var/log/relay-station}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/relay-station}"
DOMAIN="${APP_DOMAIN:-}"
PORT="${PORT:-8000}"
HOST="${HOST:-127.0.0.1}"

if [[ "${EUID}" -ne 0 ]]; then
  echo "Please run as root: sudo APP_DOMAIN=ai.example.edu bash deploy/linux/install.sh" >&2
  exit 1
fi

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd -- "${SCRIPT_DIR}/../.." && pwd)"

if [[ ! -f "${REPO_DIR}/run.py" ]]; then
  echo "Cannot find project root from ${REPO_DIR}" >&2
  exit 1
fi

apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y \
  python3 \
  python3-venv \
  python3-pip \
  nginx \
  certbot \
  python3-certbot-nginx \
  logrotate \
  curl \
  rsync \
  sqlite3

if ! getent group "${APP_GROUP}" >/dev/null; then
  groupadd --system "${APP_GROUP}"
fi

if ! id -u "${APP_USER}" >/dev/null 2>&1; then
  useradd --system --gid "${APP_GROUP}" --home-dir "${DATA_DIR}" --shell /usr/sbin/nologin "${APP_USER}"
fi

install -d -m 0755 -o root -g root "${APP_DIR}"
install -d -m 0750 -o "${APP_USER}" -g "${APP_GROUP}" "${DATA_DIR}"
install -d -m 0750 -o "${APP_USER}" -g "${APP_GROUP}" "${LOG_DIR}"
install -d -m 0750 -o "${APP_USER}" -g "${APP_GROUP}" "${BACKUP_DIR}"
install -d -m 0750 -o root -g "${APP_GROUP}" "${ENV_DIR}"

rsync -a --delete \
  --exclude ".git" \
  --exclude ".env" \
  --exclude "data" \
  --exclude "__pycache__" \
  --exclude "*.pyc" \
  "${REPO_DIR}/" "${APP_DIR}/"

python3 -m venv "${APP_DIR}/.venv"
"${APP_DIR}/.venv/bin/python" -m pip install --upgrade pip
"${APP_DIR}/.venv/bin/python" -m pip install -r "${APP_DIR}/requirements.txt"

ENV_FILE="${ENV_DIR}/relay-station.env"
if [[ ! -f "${ENV_FILE}" ]]; then
  GENERATED_SECRET="$("${APP_DIR}/.venv/bin/python" - <<'PY'
import secrets
print(secrets.token_urlsafe(48))
PY
)"
  GENERATED_PASSWORD="${ADMIN_PASSWORD:-$("${APP_DIR}/.venv/bin/python" - <<'PY'
import secrets
print(secrets.token_urlsafe(18))
PY
)}"
  cat > "${ENV_FILE}" <<EOF
APP_ENV=production
APP_DOMAIN=${DOMAIN:-ai.example.edu}
HOST=${HOST}
PORT=${PORT}
DATA_DIR=${DATA_DIR}
DB_PATH=${DATA_DIR}/relay_station.sqlite3
APP_SECRET=${APP_SECRET:-${GENERATED_SECRET}}
ADMIN_USERNAME=${ADMIN_USERNAME:-admin}
ADMIN_PASSWORD=${GENERATED_PASSWORD}
DEFAULT_FREE_POINTS=${DEFAULT_FREE_POINTS:-20000}
UPSTREAM_TIMEOUT_SECONDS=${UPSTREAM_TIMEOUT_SECONDS:-120}
ALLOW_PUBLIC_REGISTRATION=false
EOF
  chmod 0640 "${ENV_FILE}"
  chown root:"${APP_GROUP}" "${ENV_FILE}"
  if [[ -z "${ADMIN_PASSWORD:-}" ]]; then
    umask 077
    printf '%s\n' "${GENERATED_PASSWORD}" > /root/relay-station-admin-password.txt
    echo "Generated admin password saved to /root/relay-station-admin-password.txt"
  fi
else
  echo "Keeping existing ${ENV_FILE}"
fi

install -m 0644 "${APP_DIR}/deploy/linux/relay-station.service" /etc/systemd/system/relay-station.service
install -m 0755 "${APP_DIR}/deploy/linux/backup.sh" /usr/local/bin/relay-station-backup
install -m 0755 "${APP_DIR}/deploy/linux/healthcheck.sh" /usr/local/bin/relay-station-healthcheck
install -m 0644 "${APP_DIR}/deploy/linux/logrotate.conf" /etc/logrotate.d/relay-station

cat > /etc/cron.d/relay-station-backup <<EOF
SHELL=/bin/sh
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
17 3 * * * root /usr/local/bin/relay-station-backup >/dev/null 2>&1
*/5 * * * * root /usr/local/bin/relay-station-healthcheck >/dev/null 2>&1
EOF

if [[ -n "${DOMAIN}" ]]; then
  sed \
    -e "s/{{DOMAIN}}/${DOMAIN}/g" \
    -e "s/{{PORT}}/${PORT}/g" \
    "${APP_DIR}/deploy/linux/nginx.conf.template" > "/etc/nginx/sites-available/${APP_NAME}"
  ln -sfn "/etc/nginx/sites-available/${APP_NAME}" "/etc/nginx/sites-enabled/${APP_NAME}"
  nginx -t
fi

chown -R root:root "${APP_DIR}"
chown -R "${APP_USER}:${APP_GROUP}" "${DATA_DIR}" "${LOG_DIR}" "${BACKUP_DIR}"

systemctl daemon-reload
systemctl enable relay-station.service
systemctl restart relay-station.service

if [[ -n "${DOMAIN}" ]]; then
  systemctl reload nginx
  if [[ "${ENABLE_CERTBOT:-1}" == "1" ]]; then
    certbot --nginx -d "${DOMAIN}" --non-interactive --agree-tos -m "${CERTBOT_EMAIL:-admin@${DOMAIN}}" --redirect || {
      echo "Certbot failed. Service is running; fix DNS/firewall and rerun certbot manually." >&2
    }
  fi
fi

systemctl --no-pager status relay-station.service
curl -fsS "http://${HOST}:${PORT}/healthz"
echo
echo "Relay station installed."
if [[ -n "${DOMAIN}" ]]; then
  echo "Open: https://${DOMAIN}/app"
else
  echo "Set APP_DOMAIN=your.domain and rerun this script to configure Nginx HTTPS."
fi
