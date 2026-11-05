#!/bin/bash
# Prepare a fresh Debian 13 VM to run FlightLoggin'. Safe to re-run.
#
#   gcloud compute ssh flightloggin --zone=us-central1-a --project=flightloggin \
#       --command='sudo bash -s' < deploy/provision.sh
#
# Set SITES to the hostnames Caddy should serve (and get certificates for).
# Only list names whose DNS already points at this VM.
set -euo pipefail

SITES="${SITES:-}"
APP_USER=flightloggin
APP_HOME=/srv/flightloggin
ENV_FILE=/etc/flightloggin/env
DB_NAME=logbook

export DEBIAN_FRONTEND=noninteractive

echo "== swap (2 GB; the VM only has 1 GB of RAM)"
if ! swapon --show=NAME --noheadings | grep -qx /swapfile; then
    fallocate -l 2G /swapfile
    chmod 600 /swapfile
    mkswap /swapfile >/dev/null
    swapon /swapfile
    grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi
cat > /etc/sysctl.d/99-flightloggin.conf <<'EOF'
vm.swappiness = 10
EOF
sysctl -q --system

echo "== packages"
apt-get update -q
apt-get upgrade -yq
apt-get install -yq --no-install-recommends \
    postgresql postgresql-17-postgis-3 postgis \
    python3-venv python3-dev build-essential libpq-dev \
    gdal-bin \
    caddy git rsync unattended-upgrades fonts-dejavu-core
systemctl enable --now unattended-upgrades >/dev/null

echo "== postgres (tuned for 1 GB RAM, local connections only)"
PGCONF=/etc/postgresql/17/main/conf.d/flightloggin.conf
cat > "$PGCONF" <<'EOF'
listen_addresses = 'localhost'
max_connections = 30
shared_buffers = 128MB
effective_cache_size = 384MB
work_mem = 4MB
maintenance_work_mem = 64MB
# random reads on the free-tier standard disk are ~250x slower than sequential
random_page_cost = 30
EOF
systemctl restart postgresql

echo "== app user and directories"
id "$APP_USER" >/dev/null 2>&1 || \
    useradd --system --home-dir "$APP_HOME" --shell /usr/sbin/nologin "$APP_USER"
install -d -o "$APP_USER" -g "$APP_USER" -m 755 \
    "$APP_HOME" "$APP_HOME/static" "$APP_HOME/media"
install -d -o "$APP_USER" -g "$APP_USER" -m 700 \
    "$APP_HOME/uploads" "$APP_HOME/cache" "$APP_HOME/states"
install -d -o "$APP_USER" -g "$APP_USER" -m 700 "$APP_HOME/cache/matplotlib"

echo "== database role (peer auth over the local socket, no password)"
sudo -u postgres psql -qtAc "SELECT 1 FROM pg_roles WHERE rolname='$APP_USER'" | grep -q 1 || \
    sudo -u postgres createuser "$APP_USER"

echo "== environment file"
install -d -m 750 -o root -g "$APP_USER" /etc/flightloggin
if [ ! -f "$ENV_FILE" ]; then
    SECRET=$(python3 -c 'import secrets; print(secrets.token_urlsafe(50))')
    cat > "$ENV_FILE" <<EOF
DJANGO_SECRET_KEY=$SECRET
DJANGO_ALLOWED_HOSTS=flightlogg.in,www.flightlogg.in,localhost,127.0.0.1
DJANGO_CSRF_TRUSTED_ORIGINS=https://flightlogg.in,https://www.flightlogg.in
DB_NAME=$DB_NAME
DB_USER=$APP_USER
STATIC_ROOT=$APP_HOME/static
MEDIA_ROOT=$APP_HOME/media
UPLOADS_DIR=$APP_HOME/uploads
CACHE_DIR=$APP_HOME/cache
BASE_MAP_PATH=$APP_HOME/states
# Email (fill in before cutover):
# EMAIL_HOST=
# EMAIL_HOST_USER=
# EMAIL_HOST_PASSWORD=
# SENTRY_DSN=
EOF
fi
chown root:"$APP_USER" "$ENV_FILE"
chmod 640 "$ENV_FILE"

echo "== python virtualenv"
[ -x "$APP_HOME/venv/bin/python" ] || sudo -u "$APP_USER" python3 -m venv "$APP_HOME/venv"

echo "== systemd service"
cat > /etc/systemd/system/flightloggin.service <<EOF
[Unit]
Description=FlightLoggin' (gunicorn)
After=network.target postgresql.service
Requires=postgresql.service

[Service]
User=$APP_USER
Group=$APP_USER
EnvironmentFile=$ENV_FILE
Environment=DB_STATEMENT_TIMEOUT_MS=25000
Environment=MPLCONFIGDIR=$APP_HOME/cache/matplotlib
WorkingDirectory=$APP_HOME/app
ExecStart=$APP_HOME/venv/bin/gunicorn flightloggin.wsgi:application \\
    --bind 127.0.0.1:8000 --workers 2 --threads 2 --timeout 60 \\
    --max-requests 1000 --max-requests-jitter 100 --preload
Restart=always
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=$APP_HOME/media $APP_HOME/uploads $APP_HOME/cache $APP_HOME/states

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable flightloggin >/dev/null

echo "== caddy"
if [ -n "$SITES" ]; then
    cat > /etc/caddy/Caddyfile <<EOF
$SITES {
    encode zstd gzip
    reverse_proxy 127.0.0.1:8000
}
EOF
    systemctl reload-or-restart caddy
else
    echo "SITES not set; leaving /etc/caddy/Caddyfile unchanged"
fi

echo "== done"
