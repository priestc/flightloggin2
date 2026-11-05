#!/bin/bash
# Deploy a git ref (default: the current branch's HEAD) to the VM.
# Ships committed code only, so uncommitted local changes are never deployed.
#
#   deploy/deploy.sh [git-ref]
set -euo pipefail

REF="${1:-HEAD}"
ZONE=us-central1-a
PROJECT=flightloggin
VM=flightloggin
SHA=$(git rev-parse --short "$REF")

echo "Deploying $REF ($SHA) to $VM"

git archive --format=tar.gz "$REF" | gcloud compute ssh "$VM" --zone="$ZONE" --project="$PROJECT" --quiet \
    --command="sudo bash -c '
set -euo pipefail
APP=/srv/flightloggin
NEW=\$APP/app-$SHA
rm -rf \$NEW && mkdir -p \$NEW && tar xz -C \$NEW && echo $SHA > \$NEW/REVISION
chown -R flightloggin:flightloggin \$NEW
run() { sudo -u flightloggin bash -c \"set -a; . /etc/flightloggin/env; set +a; cd \$NEW; \$1\"; }
run \"\$APP/venv/bin/pip install -q --upgrade pip\"
run \"\$APP/venv/bin/pip install -q -r requirements.txt\"
run \"\$APP/venv/bin/python manage.py check --deploy --fail-level ERROR\"
run \"\$APP/venv/bin/python manage.py migrate --noinput\"
run \"\$APP/venv/bin/python manage.py collectstatic --noinput -v 0\"
# switch the symlink atomically, then restart
ln -sfn \$NEW \$APP/app.tmp && mv -T \$APP/app.tmp \$APP/app
systemctl restart flightloggin
sleep 3
systemctl is-active flightloggin
curl -s -o /dev/null -w \"local check: %{http_code}\n\" -H \"Host: flightlogg.in\" -H \"X-Forwarded-Proto: https\" http://127.0.0.1:8000/
# keep the three newest releases
ls -1dt \$APP/app-* | tail -n +4 | xargs -r rm -rf
'"
