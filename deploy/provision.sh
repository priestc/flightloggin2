#!/bin/bash
# Prepare a fresh Debian 13 server (a DigitalOcean droplet or a Google VM)
# to run FlightLoggin'. Safe to re-run.
#
#   ssh flightloggin-do2 "sudo SITES='...' BACKUP_BUCKET=... bash -s" < deploy/provision.sh
#
# Set SITES to the hostnames Caddy should serve (and get certificates for).
# Only list names whose DNS already points at this server.
#
# Postgres and gunicorn are sized from the server's RAM, and Postgres's
# planner from its disk: Google's network disks are tuned for slow random
# reads, anything else is assumed to be a local SSD.
set -euo pipefail

SITES="${SITES:-}"
APP_USER=flightloggin
APP_HOME=/srv/flightloggin
ENV_FILE=/etc/flightloggin/env
DB_NAME=logbook

export DEBIAN_FRONTEND=noninteractive

MEM_MB=$(awk '/^MemTotal:/ {print int($2 / 1024)}' /proc/meminfo)
ON_GOOGLE=0
grep -qi google /sys/class/dmi/id/product_name 2>/dev/null && ON_GOOGLE=1
# off Google, nightly dumps reach the Cloud Storage bucket with this
# service-account key (see deploy/MIGRATING.md)
GCS_KEY=/etc/flightloggin/gcs-backup-key.json
echo "== ${MEM_MB} MB of RAM, $([ $ON_GOOGLE = 1 ] && echo 'Google Cloud' || echo 'not Google Cloud')"

echo "== swap (2 GB, for spikes)"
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
    caddy git rsync zstd unattended-upgrades fonts-dejavu-core
if [ $ON_GOOGLE = 0 ]; then   # uploads backups (BACKUP_BUCKET often arrives later, with the env file)
    apt-get install -yq --no-install-recommends rclone
fi
systemctl enable --now unattended-upgrades >/dev/null

echo "== postgres (local connections only)"
if [ $ON_GOOGLE = 1 ]; then
    # random reads on Google's standard network disk are ~250x slower than
    # sequential ones
    DISK_SETTINGS="random_page_cost = 30"
else
    DISK_SETTINGS="random_page_cost = 1.1
effective_io_concurrency = 200"
fi
PGCONF=/etc/postgresql/17/main/conf.d/flightloggin.conf
cat > "$PGCONF" <<EOF
listen_addresses = 'localhost'
max_connections = 30
shared_buffers = $(( MEM_MB / 4 ))MB
effective_cache_size = $(( MEM_MB * 5 / 8 ))MB
work_mem = $([ "$MEM_MB" -ge 1800 ] && echo 8 || echo 4)MB
maintenance_work_mem = $([ "$MEM_MB" -ge 1800 ] && echo 128 || echo 64)MB
# parallel workers made crawler-driven scans pile up on one CPU
max_parallel_workers_per_gather = 0
$DISK_SETTINGS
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
# "Log in with Google" (hidden until both are set):
# GOOGLE_OAUTH_CLIENT_ID=
# GOOGLE_OAUTH_CLIENT_SECRET=
EOF
fi
chown root:"$APP_USER" "$ENV_FILE"
chmod 640 "$ENV_FILE"
if [ -n "${BACKUP_BUCKET:-}" ]; then
    sed -i '/^BACKUP_BUCKET=/d' "$ENV_FILE"
    echo "BACKUP_BUCKET=$BACKUP_BUCKET" >> "$ENV_FILE"
fi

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
# web requests only; scheduled jobs run without a limit
Environment=DB_STATEMENT_TIMEOUT_MS=5000
Environment=MPLCONFIGDIR=$APP_HOME/cache/matplotlib
WorkingDirectory=$APP_HOME/app
ExecStart=$APP_HOME/venv/bin/gunicorn flightloggin.wsgi:application \\
    --bind 127.0.0.1:8000 --workers 2 --threads 4 --timeout 60 \\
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
echo "== scheduled jobs (replace the old server's crontab)"
# Run any manage.py command as the app user with the production environment:
#   sudo flightloggin-manage shell
cat > /usr/local/bin/flightloggin-manage <<EOF
#!/bin/bash
set -e
if [ "\$(id -un)" != "$APP_USER" ]; then
    exec runuser -u $APP_USER -- "\$0" "\$@"
fi
set -a; . $ENV_FILE; set +a
export MPLCONFIGDIR=$APP_HOME/cache/matplotlib
cd $APP_HOME/app
exec $APP_HOME/venv/bin/python manage.py "\$@"
EOF
chmod 755 /usr/local/bin/flightloggin-manage

# Nightly database dump, kept locally (3 newest) and copied to Cloud Storage
# when BACKUP_BUCKET is set: with gcloud on Google Cloud (the VM's own
# account), elsewhere with rclone and the key in $GCS_KEY. The bucket's
# lifecycle rule prunes old copies.
install -d -o root -g root -m 700 /var/backups/flightloggin
cat > /usr/local/sbin/flightloggin-backup <<EOF
#!/bin/bash
set -euo pipefail
set -a; . $ENV_FILE; set +a
DIR=/var/backups/flightloggin
OUT=\$DIR/\$(hostname)-$DB_NAME-\$(date +%F).dump
runuser -u postgres -- pg_dump --format=custom --compress=zstd:3 $DB_NAME > "\$OUT.tmp"
mv "\$OUT.tmp" "\$OUT"
ls -1t "\$DIR"/*-$DB_NAME-*.dump | tail -n +4 | xargs -r rm -f
echo "dumped \$(du -h "\$OUT" | cut -f1) to \$OUT"
if [ -z "\${BACKUP_BUCKET:-}" ]; then
    exit 0
elif [ -f $GCS_KEY ]; then
    gcs() { rclone --gcs-service-account-file $GCS_KEY --gcs-bucket-policy-only "\$@"; }
    gcs copy "\$OUT" ":gcs:\$BACKUP_BUCKET/db/"
    gcs copy $APP_HOME/uploads ":gcs:\$BACKUP_BUCKET/uploads"
elif command -v gcloud >/dev/null; then
    gcloud storage cp --quiet "\$OUT" "gs://\$BACKUP_BUCKET/db/"
    gcloud storage rsync --recursive --quiet $APP_HOME/uploads "gs://\$BACKUP_BUCKET/uploads"
else
    echo "can't copy to gs://\$BACKUP_BUCKET: put a service-account key in $GCS_KEY" >&2
    exit 1
fi
echo "copied to gs://\$BACKUP_BUCKET"
EOF
chmod 700 /usr/local/sbin/flightloggin-backup

# Emails the admins the failed unit's log (see main/management/commands/notify_failure.py)
cat > /etc/systemd/system/flightloggin-notify-failure@.service <<'EOF'
[Unit]
Description=Email the admins that %i failed

[Service]
Type=oneshot
ExecStart=/bin/sh -c 'journalctl -u %i -n 60 --no-pager | /usr/local/bin/flightloggin-manage notify_failure %i'
EOF

# job name | OnCalendar | command
# Times are in America/Chicago because Django sets the process timezone from
# settings.TIME_ZONE, and the code uses datetime.date.today() to decide whose
# logbook changed "today". (The old crontab ran on Pacific time, so its 23:50
# daily backup actually ran at 01:50 the next day and missed most edits.)
JOBS="
calc-stats|*-*-* 00/3:01|/usr/local/bin/flightloggin-manage calc_stats
calc-type-stats|*-*-* 03:40|/usr/local/bin/flightloggin-manage calc_type_stats
backup-email-daily|*-*-* 23:50|/usr/local/bin/flightloggin-manage email_backup --daily
backup-email-weekly|*-*-01,07,14,21 04:30|/usr/local/bin/flightloggin-manage email_backup --weekly
backup-email-biweekly|*-*-01,14 03:30|/usr/local/bin/flightloggin-manage email_backup --biweekly
backup-email-monthly|*-*-01 05:30|/usr/local/bin/flightloggin-manage email_backup --monthly
clear-sessions|Sun *-*-* 04:10|/usr/local/bin/flightloggin-manage clearsessions
db-backup|*-*-* 02:15|/usr/local/sbin/flightloggin-backup
"
echo "$JOBS" | while IFS='|' read -r name when cmd; do
    [ -n "$name" ] || continue
    cat > "/etc/systemd/system/flightloggin-$name.service" <<EOF
[Unit]
Description=FlightLoggin' $name
After=postgresql.service
OnFailure=flightloggin-notify-failure@%n.service

[Service]
Type=oneshot
ExecStart=$cmd
Nice=10
EOF
    cat > "/etc/systemd/system/flightloggin-$name.timer" <<EOF
[Unit]
Description=FlightLoggin' $name

[Timer]
OnCalendar=$when America/Chicago
RandomizedDelaySec=60

[Install]
WantedBy=timers.target
EOF
done
# db-backup should still run if the VM was down at 02:15
sed -i 's/^RandomizedDelaySec=60$/RandomizedDelaySec=60\nPersistent=true/' \
    /etc/systemd/system/flightloggin-db-backup.timer

systemctl daemon-reload
systemctl enable flightloggin >/dev/null
# Timers only run once the real site is served from here, so a test VM
# doesn't email users or overwrite stats. Turn them on with ENABLE_JOBS=1.
for t in /etc/systemd/system/flightloggin-*.timer; do
    if [ "${ENABLE_JOBS:-0}" = 1 ] || [ "$(basename "$t")" = flightloggin-db-backup.timer ]; then
        systemctl enable --now "$(basename "$t")" >/dev/null
    fi
done

echo "== caddy"
# Writes the Caddyfile for the given hostnames and reloads Caddy:
#   sudo flightloggin-caddyfile flightlogg.in www.flightlogg.in 1-2-3-4.sslip.io
# A www. name whose bare name is also listed redirects there permanently.
# *.sslip.io names are test addresses: crawlers are turned away there.
cat > /usr/local/sbin/flightloggin-caddyfile <<'SCRIPT'
#!/bin/bash
set -euo pipefail
[ "$#" -ge 1 ] || { echo "usage: flightloggin-caddyfile HOSTNAME..." >&2; exit 1; }
live=() test=() redirects=""
for h in "$@"; do
    bare=${h#www.}
    if [ "$bare" != "$h" ] && [[ " $* " == *" $bare "* ]]; then
        redirects+="
$h {
    redir https://$bare{uri} permanent
}
"
    elif [[ $h == *.sslip.io ]]; then
        test+=("$h")
    else
        live+=("$h")
    fi
done
{
    cat <<'EOF'
(app) {
    encode zstd gzip
    log {
        output file /var/log/caddy/access.log {
            roll_size 50MiB
            roll_keep 3
        }
        format json
    }
    reverse_proxy 127.0.0.1:8000
}
EOF
    if [ "${#live[@]}" -gt 0 ]; then
        printf '\n%s {\n    import app\n}\n' "${live[*]}"
    fi
    # test addresses: keep crawlers out (their errors email the admins, and
    # their traffic swamps the server)
    if [ "${#test[@]}" -gt 0 ]; then
        cat <<EOF

${test[*]} {
    @crawlers header_regexp User-Agent (?i)(bot|crawl|spider|slurp|facebookexternalhit|meta-externalagent)
    respond @crawlers "test server" 403
    respond /robots.txt \`User-agent: *
Disallow: /
\` 200
    import app
}
EOF
    fi
    printf '%s' "$redirects"
} > /etc/caddy/Caddyfile.new
install -d -o caddy -g caddy /var/log/caddy
caddy validate --adapter caddyfile --config /etc/caddy/Caddyfile.new >/dev/null 2>&1 \
    || { caddy validate --adapter caddyfile --config /etc/caddy/Caddyfile.new; exit 1; }
mv /etc/caddy/Caddyfile.new /etc/caddy/Caddyfile
systemctl reload-or-restart caddy
SCRIPT
chmod 755 /usr/local/sbin/flightloggin-caddyfile
if [ -n "$SITES" ]; then
    # shellcheck disable=SC2086  # SITES is a space-separated list
    /usr/local/sbin/flightloggin-caddyfile $SITES
else
    echo "SITES not set; leaving /etc/caddy/Caddyfile unchanged"
fi

echo "== done"
