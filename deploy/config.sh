# Settings shared by the scripts in deploy/. Sourced, not run.

# ssh destination (an alias from ~/.ssh/config) of the provision.sh-built
# server that serves the site, or is being prepared to. deploy.sh deploys
# there and cutover-from-do.sh moves the site there. Update it after a
# migration. (flightloggin-gcp, the Google VM, is a test server now:
# FL_HOST=flightloggin-gcp deploy/deploy.sh)
PROD_HOST="${FL_HOST:-flightloggin-do2}"

# Hostnames Caddy serves and gets certificates for on the production server.
# (FL_DOMAINS overrides it, e.g. to rehearse a migration on test hostnames.)
DOMAINS="${FL_DOMAINS:-flightlogg.in www.flightlogg.in}"

# Cloud Storage bucket for nightly database dumps (empty to keep them local only).
BACKUP_BUCKET="flightloggin-backups"
