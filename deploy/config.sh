# Settings shared by the scripts in deploy/. Sourced, not run.

# ssh destination (an alias from ~/.ssh/config) of the server currently
# serving the site. Update this after a migration.
PROD_HOST="${FL_HOST:-flightloggin-gcp}"

# Hostnames Caddy serves and gets certificates for on the production server.
# (FL_DOMAINS overrides it, e.g. to rehearse a migration on test hostnames.)
DOMAINS="${FL_DOMAINS:-flightlogg.in www.flightlogg.in}"

# Cloud Storage bucket for nightly database dumps (empty to keep them local only).
BACKUP_BUCKET="flightloggin-backups"
