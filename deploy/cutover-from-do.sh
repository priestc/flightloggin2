#!/bin/bash
# One-time move of flightlogg.in from the old DigitalOcean server (Python 2,
# Django 1.5, Postgres 9.1 + PostGIS 1.5, nginx/uWSGI) to the new server
# ($PROD_HOST in deploy/config.sh), which must already be running the app:
#   deploy/migrate.sh prepare flightloggin-gcp flightloggin-do2
# Later moves between servers built by provision.sh use deploy/migrate.sh.
#
#   deploy/cutover-from-do.sh check         look at both servers; changes nothing
#   deploy/cutover-from-do.sh install-pause put the pause switch on DO (no effect yet)
#   deploy/cutover-from-do.sh rehearse      full copy to the new server while DO stays live
#   deploy/cutover-from-do.sh cutover       pause DO, final copy, verify, then DNS
#   deploy/cutover-from-do.sh dns           (after cutover) wait for DNS, turn on HTTPS
#
# The new server is called "the VM" below.
#   deploy/cutover-from-do.sh abort         undo the pause on DO (only before DNS moves)
#
# The copy: pg_dump on DO -> postgis_restore on the VM (converts PostGIS 1.5
# to 3) into a scratch database -> compared with DO table by table -> Django
# migrations (--fake-initial) -> sequences fixed -> swapped in.
set -euo pipefail
. "$(dirname "$0")/migrate.sh"     # helpers: bold, die, confirm, as_root, swap_in, ...

DO=flightloggin                    # ssh alias of the DigitalOcean server
DO_IP=198.199.100.236              # its address (flightlogg.in stops resolving to it after the move)
VM=$PROD_HOST                      # the new server (deploy/config.sh)
DO_APP=/home/chris/flightloggin2
DO_FLAG=/home/chris/fl-read-only
DO_UPLOADS=/var/fl-uploads
DUMP=/var/tmp/fl-do.dump           # on the VM
LOGDIR=/var/tmp/fl-do-restore      # on the VM
# Restore errors that are expected: objects owned by DO's roles, and PostGIS
# 1.5 internals (old types, functions, operator classes) that PostGIS 3
# replaces. Anything else stops a real cutover.
EXPECTED_RESTORE_ERRORS=$(printf '%s|' \
    'role "(chris|postgres)" does not exist' \
    'already exists' \
    'postgis-1\.5' \
    '(function|aggregate) (public\.)?[a-z0-9_]+\(.*\) does not exist' \
    'type "(public\.)?(chip|box3d_extent|pgis_abs)" does not exist' \
    'operator class "public\.gist_geometry_ops"' \
    'must be superuser to create (a base type|an operator class)' \
    'must be owner of (extension|view geometry_columns|table spatial_ref_sys)' \
    'permission denied for (schema|language|table spatial_ref_sys|view geometry_columns)' \
    'must be able to SET ROLE "postgres"')
EXPECTED_RESTORE_ERRORS=${EXPECTED_RESTORE_ERRORS%|}
# PostGIS bookkeeping tables differ between versions by design
SKIP_TABLES="'spatial_ref_sys','geometry_columns','geography_columns','django_session'"

do_sql() { ssh -o BatchMode=yes "$DO" "psql -XAtq -v ON_ERROR_STOP=1 -d $DB"; }
vm_manage_incoming() {  # run manage.py on the VM against the scratch database
    ssh "$VM" "sudo -u flightloggin bash -c 'set -a; . /etc/flightloggin/env; DB_NAME=$INCOMING; set +a; export MPLCONFIGDIR=$APP_HOME/cache/matplotlib; cd $APP_HOME/app && $APP_HOME/venv/bin/python manage.py $*'"
}

# --- checks ------------------------------------------------------------------

cmd_check() {
    bold "DigitalOcean ($DO)"
    ssh -o BatchMode=yes "$DO" "bash -s" <<EOF
echo "postgres:  \$(psql --version | head -1 | awk '{print \$3}')"
echo "database:  \$(psql -XAtqd $DB -c "select pg_size_pretty(pg_database_size('$DB')) || ', owner ' || pg_get_userbyid(datdba) from pg_database where datname='$DB'")"
echo "superuser: \$(psql -XAtqd $DB -c 'select rolsuper from pg_roles where rolname=current_user')"
echo "uploads:   \$(ls $DO_UPLOADS | wc -l) files, \$(du -sh $DO_UPLOADS | cut -f1)"
echo "pause:     \$(grep -q readonly_mode $DO_APP/flightloggin/wsgi.py && echo installed || echo 'not installed (run install-pause)')"
echo "edits:     \$([ -f $DO_FLAG ] && echo PAUSED || echo allowed)"
echo "cron jobs: \$(crontab -l | grep -c '^[^#]')"
EOF
    bold "new server ($VM, $(host_ip "$VM"))"
    ssh -o BatchMode=yes "$VM" "sudo bash -s" <<EOF
echo "revision:  \$(cat $APP_HOME/app/REVISION)"
echo "app:       \$(systemctl is-active flightloggin)"
echo "converter: \$(command -v postgis_restore || echo MISSING)"
echo "disk free: \$(df -h --output=avail / | tail -1 | tr -d ' ')"
echo "memory:    \$(free -m | awk '/^Mem:/ {print \$2 " MB"}')"
echo "email:     \$(grep -q '^EMAIL_HOST_PASSWORD=.' /etc/flightloggin/env && echo configured || echo 'NOT configured')"
echo "backups:   \$(if ! grep -q '^BACKUP_BUCKET=.' /etc/flightloggin/env; then echo 'local only'; elif [ -f /etc/flightloggin/gcs-backup-key.json ] || command -v gcloud >/dev/null; then echo 'local + Cloud Storage'; else echo 'NO KEY for Cloud Storage'; fi)"
echo "timers on: \$(systemctl list-units 'flightloggin-*.timer' --state=active --no-legend --plain | wc -l)"
EOF
    bold "DNS"
    local ns; ns=$(authoritative_ns)
    for d in $DOMAINS; do echo "$d -> $(resolve "$d" "$ns")"; done
    echo "TTL: $(dig +noall +answer "@$ns" "$FIRST_DOMAIN" A | awk '{print $2}' | head -1)s (lower it to 60 the day before)"
}

cmd_install-pause() {
    bold "installing the pause switch on $DO (it does nothing until cutover)"
    scp -q deploy/do-cutover/readonly_mode.py "$DO:$DO_APP/flightloggin/readonly_mode.py"
    ssh "$DO" "bash -s" <<EOF
set -e
cd $DO_APP/flightloggin
if ! grep -q readonly_mode wsgi.py; then
    cp wsgi.py wsgi.py.before-readonly
    printf '\n# pause switch for the server move (deploy/cutover-from-do.sh)\nfrom flightloggin.readonly_mode import ReadOnly\napplication = ReadOnly(application)\n' >> wsgi.py
fi
touch wsgi.py   # uWSGI reloads when this file changes
EOF
    local i code
    for i in $(seq 20); do
        code=$(curl -s -o /dev/null -w '%{http_code}' "https://$FIRST_DOMAIN/" || true)
        [ "$code" = 200 ] && break; sleep 2
    done
    [ "$code" = 200 ] || die "the site returned $code after the reload; restore with: ssh $DO 'cd $DO_APP/flightloggin && cp wsgi.py.before-readonly wsgi.py && touch wsgi.py'"
    echo "site: 200"
    code=$(curl -s -o /dev/null -w '%{http_code}' -X POST -H 'X-FL-Readonly-Test: 1' "https://$FIRST_DOMAIN/")
    [ "$code" = 503 ] || die "the test request wasn't paused (got $code)"
    curl -s -H 'X-FL-Readonly-Test: 1' "https://$FIRST_DOMAIN/" | grep -q 'is moving to a new server' \
        || die "the test request didn't show the banner"
    echo "pause switch works (tested with a header only this request sends; nobody else was paused)"
}

# --- the copy ----------------------------------------------------------------

fingerprint_sql() {  # SQL that works on both Postgres 9.1 and 17, built from DO's schema
    local tables seqs t cols
    tables=$(echo "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relname NOT IN ($SKIP_TABLES) ORDER BY 1" | do_sql)
    seqs=$(echo "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' AND c.relkind = 'S' ORDER BY 1" | do_sql)
    echo "SET extra_float_digits = 0; SET TIME ZONE 'UTC';"
    for t in $tables; do echo "SELECT 'rows $t ' || count(*) FROM \"$t\";"; done
    for t in $seqs; do echo "SELECT 'seq $t ' || last_value FROM \"$t\";"; done
    echo "SELECT 'index ' || indexname FROM pg_indexes WHERE schemaname = 'public' AND tablename NOT IN ($SKIP_TABLES) ORDER BY indexname::text COLLATE \"C\";"
    for t in $HASHED_TABLES; do
        cols=$(echo "SELECT string_agg(quote_ident(column_name), ',' ORDER BY ordinal_position) FROM information_schema.columns WHERE table_schema = 'public' AND table_name = '$t'" | do_sql)
        echo "SELECT 'hash $t ' || coalesce(sum(('x' || left(md5(ROW($cols)::text), 15))::bit(60)::bigint::numeric), 0) FROM \"$t\";"
    done
}

verify_from_do() {
    local strict=$1 dir
    bold "verifying the copy against DigitalOcean (every table's rows, sequences, user data contents)"
    dir=$(mktemp -d)
    fingerprint_sql > "$dir/sql"
    do_sql < "$dir/sql" > "$dir/old" & local p1=$!
    sql "$VM" "$INCOMING" < "$dir/sql" > "$dir/new" & local p2=$!
    wait "$p1" && wait "$p2" || die "couldn't fingerprint the databases"
    if diff "$dir/old" "$dir/new" > "$dir/diff"; then
        echo "identical: $(grep -c '^rows' "$dir/old") tables, $(grep -c '^seq' "$dir/old") sequences, $(grep -c '^index' "$dir/old") indexes, $(grep -c '^hash' "$dir/old") content hashes"
    elif [ "$strict" = strict ]; then
        cat "$dir/diff"
        die "the copy doesn't match DigitalOcean (above). The VM wasn't switched over. Edits on DO are still paused: rerun cutover, or 'deploy/cutover-from-do.sh abort' to resume them."
    else
        echo "differences (expected while DO is still taking edits):"
        diff <(sed 's/ [^ ]*$//' "$dir/old" | sort) <(sed 's/ [^ ]*$//' "$dir/new" | sort) | sed -n 's/^[<>] /  only on one side: /p' | head
        join <(sort "$dir/old" | awk '{print $1"_"$2, $3}') <(sort "$dir/new" | awk '{print $1"_"$2, $3}') \
            | awk '$2 != $3 {print "  " $1 ": DO " $2 ", VM " $3}' | head -20
    fi
    rm -rf "$dir"
}

copy_from_do() {
    local strict=$1 start t0
    start=$(date +%s)
    bold "dumping DigitalOcean's database to the VM"
    as_root "$VM" <<EOF
sudo -u postgres dropdb --if-exists $INCOMING
sudo -u postgres createdb -O flightloggin $INCOMING
sudo -u postgres psql -XAtq -d $INCOMING -c 'CREATE EXTENSION postgis'
rm -f $DUMP; install -d -m 700 -o flightloggin $LOGDIR
EOF
    # sessions aren't copied: the new site's secret key differs, so everyone
    # signs in again once anyway (and most of that table is expired)
    local nice=nice
    if [ "$strict" = strict ]; then nice=; fi
    ssh "$DO" "$nice pg_dump --format=custom --compress=1 -T django_session $DB" \
        | ssh "$VM" "sudo -u flightloggin tee $DUMP > /dev/null"
    echo "dumped $(ssh "$VM" "du -h $DUMP | cut -f1") in $(elapsed "$start")"

    bold "converting PostGIS 1.5 -> 3 and restoring"
    t0=$(date +%s)
    ssh "$VM" "sudo -u flightloggin bash -c 'postgis_restore $DUMP 2> $LOGDIR/convert.log | psql -XAq -d $INCOMING > $LOGDIR/restore.log 2> $LOGDIR/errors.log'; sudo rm -f $DUMP"
    # errors expected from objects owned by DO's roles and old PostGIS internals
    local unexpected
    unexpected=$(ssh "$VM" "sudo grep '^ERROR' $LOGDIR/errors.log" | grep -vE "$EXPECTED_RESTORE_ERRORS" | sort | uniq -c | sort -rn | head || true)
    echo "restored in $(elapsed "$t0")"
    if [ -n "$unexpected" ]; then
        echo "unexpected restore errors (full log: $VM:$LOGDIR/errors.log):"; echo "$unexpected"
        if [ "$strict" = strict ]; then die "unexpected restore errors; not switching over"; fi
    fi

    verify_from_do "$strict"

    bold "upgrading the schema (Django migrations) and fixing sequences"
    t0=$(date +%s)
    vm_manage_incoming "migrate --fake-initial --noinput" | grep -vE '^  (Apply|Fake|Render)' || true
    # Postgres 9.1 left some sequences behind their tables' highest id
    sql "$VM" "$INCOMING" <<'EOF'
DO $$
DECLARE r record; hi bigint; cur bigint; hi_check int;
BEGIN
  FOR r IN SELECT s.relname AS seq, t.relname AS tbl, a.attname AS col
           FROM pg_class s
           JOIN pg_depend d ON d.objid = s.oid AND d.deptype = 'a'
           JOIN pg_class t ON t.oid = d.refobjid
           JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = d.refobjsubid
           WHERE s.relkind = 'S' LOOP
    EXECUTE format('SELECT last_value FROM %I', r.seq) INTO cur;
    -- only when the next ids handed out would collide with existing rows;
    -- deliberate outliers (e.g. the placeholder users 999999 and 2147483647)
    -- far above the sequence are left alone
    EXECUTE format('SELECT max(%I) FROM %I WHERE %I > $1 AND %I <= $1 + 10000000',
                   r.col, r.tbl, r.col, r.col) INTO hi USING cur;
    IF hi IS NOT NULL THEN
      EXECUTE format('SELECT 1 FROM %I WHERE %I > $1 AND %I <= $1 + 1000 LIMIT 1',
                     r.tbl, r.col, r.col) INTO hi_check USING cur;
      IF hi_check IS NOT NULL THEN
        PERFORM setval(quote_ident(r.seq), hi);
        RAISE NOTICE 'sequence % was behind its table: moved from % to %', r.seq, cur, hi;
      END IF;
    END IF;
  END LOOP;
END $$;
EOF
    ssh "$VM" "sudo -u postgres vacuumdb --quiet --analyze-only $INCOMING"
    echo "schema, sequences and statistics done in $(elapsed "$t0")"

    swap_in "$VM"

    bold "copying uploaded logbook files"
    ssh "$DO" "tar -C $DO_UPLOADS -cf - . | gzip -1" \
        | ssh "$VM" "gzip -d | sudo tar -C $APP_HOME/uploads -xf - --no-same-owner && sudo chown -R flightloggin:flightloggin $APP_HOME/uploads"
    local n_do n_vm
    n_do=$(ssh "$DO" "ls $DO_UPLOADS | wc -l"); n_vm=$(ssh "$VM" "sudo ls $APP_HOME/uploads | wc -l")
    echo "uploads: $n_do on DO, $n_vm on the VM"
    if [ "$n_vm" -lt "$n_do" ]; then
        if [ "$strict" = strict ]; then die "uploads are missing on the VM"; fi
        warn "the VM has fewer uploads than DO"
    fi

    wait_for_site "$VM" "$(test_host "$VM")"
    echo "total: $(elapsed "$start")"
}

# --- commands ----------------------------------------------------------------

cmd_rehearse() {
    bold "rehearsal: copy everything to $VM while DigitalOcean keeps running normally"
    echo "(only reads from DO; replaces the VM's database, which isn't live yet)"
    copy_from_do loose
}

pause_do() {
    ssh "$DO" "bash -s" <<EOF
set -e
# stop the old cron jobs so DO doesn't email backups or write stats too
# (saved once, so running this twice can't lose the original)
if [ ! -f ~/crontab.before-move ]; then
    crontab -l > ~/crontab.before-move
    sed 's/^\([^#]\)/#MOVED# \1/' ~/crontab.before-move | crontab -
fi
touch $DO_FLAG
PGOPTIONS="-c default_transaction_read_only=off" psql -XAtq -d $DB -c "ALTER DATABASE $DB SET default_transaction_read_only = on"
psql -XAtq -d $DB -c "SELECT pg_terminate_backend(procpid) FROM pg_stat_activity WHERE datname = '$DB' AND procpid <> pg_backend_pid()" > /dev/null
EOF
}

cmd_cutover() {
    bold "preflight"
    ssh "$DO" "grep -q readonly_mode $DO_APP/flightloggin/wsgi.py" || die "run install-pause first"
    [ "$(curl -s -o /dev/null -w '%{http_code}' -X POST -H 'X-FL-Readonly-Test: 1' "https://$FIRST_DOMAIN/")" = 503 ] \
        || die "DO's pause switch isn't answering; run install-pause again"
    ssh "$VM" "sudo grep -q '^EMAIL_HOST_PASSWORD=.' /etc/flightloggin/env" || die "email isn't configured on $VM"
    [ "$(resolve "$FIRST_DOMAIN" "$(authoritative_ns)")" = "$DO_IP" ] || die "$FIRST_DOMAIN doesn't point at DO"
    wait_for_site "$VM" "$(test_host "$VM")"
    cmd_check

    confirm "Next: edits on DigitalOcean are paused (it stays readable) while the data is copied and checked."
    local pause_start; pause_start=$(date +%s)
    bold "pausing edits on DigitalOcean"
    pause_do
    copy_from_do strict

    bold "turning on scheduled jobs on $VM"
    ssh "$VM" "sudo bash -c 'for t in /etc/systemd/system/flightloggin-*.timer; do systemctl enable --now \$(basename \$t) >/dev/null 2>&1; done; systemctl list-units \"flightloggin-*.timer\" --state=active --no-legend --plain | wc -l'" | xargs echo "timers on:"

    bold "point DNS at the VM"
    cat <<EOF
Every flight is on the VM, and edits on DigitalOcean have been paused for $(elapsed "$pause_start").
In Route 53 (Hosted zones -> flightlogg.in), change the A record for $FIRST_DOMAIN
to $(host_ip "$VM") and save. Leave me.flightlogg.in and stats.flightlogg.in alone.

Then run:   deploy/cutover-from-do.sh dns
To back out instead (only before changing DNS):   deploy/cutover-from-do.sh abort
EOF
}

cmd_dns() {
    local vm_ip ns th; vm_ip=$(host_ip "$VM"); ns=$(authoritative_ns); th=$(test_host "$VM")
    bold "waiting for DNS to point $FIRST_DOMAIN at $vm_ip"
    until [ "$(resolve "$FIRST_DOMAIN" "$ns")" = "$vm_ip" ]; do
        echo "  Route 53 still says $(resolve "$FIRST_DOMAIN" "$ns")"; sleep 10
    done
    echo "  Route 53 -> $vm_ip"
    # Caddy can only get a certificate once DNS points here, so add the
    # domains now; it fetches one within a few seconds
    bold "turning on HTTPS for $DOMAINS"
    ssh "$VM" "sudo bash -c 'cat > /etc/caddy/Caddyfile && systemctl reload caddy'" <<EOF
$DOMAINS $th {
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
    for d in $DOMAINS; do wait_for_site "$VM" "$d"; done
    for r in 8.8.8.8 1.1.1.1; do
        until [ "$(resolve "$FIRST_DOMAIN" "$r")" = "$vm_ip" ]; do
            echo "  $r still says $(resolve "$FIRST_DOMAIN" "$r")"; sleep 15
        done
        echo "  $r -> $vm_ip"
    done
    bold "done: flightlogg.in is served from $VM"
    cat <<EOF
DigitalOcean stays paused (read-only, banner) for anyone with old DNS cached.
In a day or two: raise the TTL again, then shut DO down.
EOF
}

cmd_abort() {
    local ns; ns=$(authoritative_ns)
    if [ "$(resolve "$FIRST_DOMAIN" "$ns")" != "$DO_IP" ] && [ "${2:-}" != --force ]; then
        die "$FIRST_DOMAIN already points at the VM; resuming DO now would split users across two databases (--force overrides)"
    fi
    ssh "$DO" "bash -s" <<EOF
set -e
PGOPTIONS="-c default_transaction_read_only=off" psql -XAtq -d $DB -c "ALTER DATABASE $DB RESET default_transaction_read_only"
rm -f $DO_FLAG
if [ -f ~/crontab.before-move ]; then crontab ~/crontab.before-move && rm ~/crontab.before-move; fi
EOF
    as_root "$VM" <<'EOF'
for t in /etc/systemd/system/flightloggin-*.timer; do
    t=$(basename "$t")
    [ "$t" = flightloggin-db-backup.timer ] || systemctl disable --now "$t" 2>/dev/null
done
EOF
    echo "DigitalOcean is taking edits again (cron restored); the VM's scheduled emails are off again"
}

[ "$#" -ge 1 ] || { sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'; exit 1; }
case "$1" in
    check|install-pause|rehearse|cutover|dns|abort) "cmd_$1" "$@" ;;
    *) die "unknown command: $1" ;;
esac
