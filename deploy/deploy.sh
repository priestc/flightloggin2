#!/bin/bash
# Deploy a git ref (default: the current branch's HEAD) to a server built by
# deploy/provision.sh. Ships committed code only, so uncommitted local changes
# are never deployed.
#
#   deploy/deploy.sh [git-ref]                 # to the production server
#   FL_HOST=some-ssh-alias deploy/deploy.sh    # to another server
set -euo pipefail
cd "$(dirname "$0")/.."
. deploy/config.sh

REF="${1:-HEAD}"
HOST="$PROD_HOST"
SHA=$(git rev-parse --short "$REF")

echo "Deploying $REF ($SHA) to $HOST"

git archive --format=tar.gz "$REF" | ssh "$HOST" "cat > /tmp/flightloggin-$SHA.tar.gz"

ssh "$HOST" "sudo bash -s" <<EOF
set -euo pipefail
APP=/srv/flightloggin
NEW=\$APP/app-$SHA
rm -rf \$NEW && mkdir -p \$NEW
tar xzf /tmp/flightloggin-$SHA.tar.gz -C \$NEW && rm /tmp/flightloggin-$SHA.tar.gz
echo $SHA > \$NEW/REVISION
chown -R flightloggin:flightloggin \$NEW
run() { sudo -u flightloggin bash -c "set -a; . /etc/flightloggin/env; set +a; cd \$NEW; \$1"; }
run "\$APP/venv/bin/pip install -q --upgrade pip"
run "\$APP/venv/bin/pip install -q -r requirements.txt"
run "\$APP/venv/bin/python manage.py check --deploy --fail-level ERROR"
run "\$APP/venv/bin/python manage.py migrate --noinput"
run "\$APP/venv/bin/python manage.py collectstatic --noinput -v 0"
# switch the symlink atomically, then restart
ln -sfn \$NEW \$APP/app.tmp && mv -T \$APP/app.tmp \$APP/app
systemctl restart flightloggin
for i in \$(seq 30); do
    code=\$(curl -s -o /dev/null -w "%{http_code}" -H "Host: flightlogg.in" -H "X-Forwarded-Proto: https" http://127.0.0.1:8000/ || true)
    [ "\$code" = 200 ] && break
    sleep 2
done
echo "local check: \$code"
[ "\$code" = 200 ]
# keep the three newest releases
ls -1dt \$APP/app-* | tail -n +4 | xargs -r rm -rf
EOF
