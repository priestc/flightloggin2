#!/bin/bash
# Move FlightLoggin' to a new server without losing data, with the site
# readable the whole time and edits paused only for the final copy.
# Full walkthrough: deploy/MIGRATING.md
#
#   deploy/migrate.sh check    OLD NEW   look before you leap; changes nothing
#   deploy/migrate.sh prepare  OLD NEW   build NEW from a live copy; site stays up
#   deploy/migrate.sh sync     OLD NEW   re-copy the data to NEW (a timed rehearsal)
#   deploy/migrate.sh cutover  OLD NEW [--no-dns]
#                                        pause edits, final copy, verify, move DNS
#   deploy/migrate.sh dns      OLD NEW   (after cutover --no-dns) wait for DNS to move
#   deploy/migrate.sh abort    OLD       undo cutover's pause (only before DNS moves)
#   deploy/migrate.sh finish   OLD       after DNS has moved: shut OLD's app down
#   deploy/migrate.sh status   HOST...
#
# OLD and NEW are ssh destinations (aliases in ~/.ssh/config) for Debian 13
# servers where your user can sudo without a password. OLD must have been set
# up by deploy/provision.sh; NEW can be a fresh, empty VM.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
. deploy/config.sh

APP_HOME=/srv/flightloggin
DB=logbook
INCOMING=logbook_incoming
PREVIOUS=logbook_previous
READ_ONLY_FLAG=/etc/flightloggin/read-only
CADDY_DATA=/var/lib/caddy/.local/share/caddy
# tables whose contents (not just row counts) are compared after the copy
HASHED_TABLES="auth_user profile_profile logbook_flight plane_plane records_records records_nonflight airport_location tagging_tag tagging_taggeditem"
FIRST_DOMAIN=${DOMAINS%% *}

bold() { printf '\n\033[1m== %s\033[0m\n' "$*"; }
warn() { printf '\033[33mWARNING: %s\033[0m\n' "$*" >&2; }
die() { printf '\033[31mERROR: %s\033[0m\n' "$*" >&2; exit 1; }
confirm() {
    local a
    if [ "${MIGRATE_ASSUME_YES:-}" = 1 ]; then echo "$1 (MIGRATE_ASSUME_YES=1)"; return; fi
    read -r -p "$1 Type yes to continue: " a </dev/tty
    [ "$a" = yes ] || die "stopped; nothing more was changed"
}
# run a root bash script (given on stdin) on a host
as_root() { ssh -o BatchMode=yes "$1" "sudo bash -euo pipefail -s"; }
# run SQL (given on stdin) as the postgres superuser; prints unaligned rows
sql() { ssh -o BatchMode=yes "$1" "sudo -u postgres psql -XAtq -v ON_ERROR_STOP=1 -d ${2:-$DB}"; }
elapsed() { local s=$(( $(date +%s) - $1 )); printf '%dm%02ds' $((s / 60)) $((s % 60)); }

host_ip() {
    local name
    name=$(ssh -G "$1" 2>/dev/null | awk '$1 == "hostname" {print $2}')
    if [[ $name =~ ^[0-9.]+$ ]]; then echo "$name"; else dig +short "$name" A | tail -1; fi
}
test_host() { local ip; ip=$(host_ip "$1"); echo "${ip//./-}.sslip.io"; }
revision() { ssh -o BatchMode=yes "$1" "cat $APP_HOME/app/REVISION 2>/dev/null || echo none"; }
authoritative_ns() {
    local zone
    zone=$(echo "$FIRST_DOMAIN" | awk -F. '{print $(NF-1) "." $NF}')
    dig +short NS "$zone" | head -1
}
# the IP a resolver currently returns for a name (following CNAMEs)
resolve() { dig +short "@$2" "$1" A | tail -1; }

need_args() { [ "$#" -ge 3 ] || die "usage: deploy/migrate.sh $1 OLD NEW"; }

# --- checks ------------------------------------------------------------------

cmd_check() {
    need_args check "$@"; local old=$2 new=$3 ok=1
    for h in "$old" "$new"; do
        bold "$h"
        ssh -o BatchMode=yes -o ConnectTimeout=10 "$h" "sudo -n true" 2>/dev/null \
            || die "can't ssh to $h and sudo without a password"
        as_root "$h" <<'EOF'
. /etc/os-release; echo "os:        $PRETTY_NAME"
echo "postgres:  $(psql --version 2>/dev/null | awk '{print $3}' || echo none)"
echo "disk free: $(df -h --output=avail / | tail -1 | tr -d ' ')"
echo "memory:    $(free -m | awk '/^Mem:/ {print $2 " MB"}')"
echo "revision:  $(cat /srv/flightloggin/app/REVISION 2>/dev/null || echo 'not deployed')"
if [ -f /etc/flightloggin/read-only ]; then echo "READ-ONLY: yes (edits are paused)"; fi
EOF
    done

    bold "compatibility"
    local rev old_pg new_pg
    rev=$(revision "$old")
    [ "$rev" != none ] || die "$old has no deployed app; is it really the old server?"
    git cat-file -e "$rev^{commit}" 2>/dev/null \
        || die "revision $rev (running on $old) isn't in this git checkout; git fetch first"
    echo "app revision on $old: $rev (present locally)"
    old_pg=$(ssh "$old" "psql --version | grep -oE '[0-9]+' | head -1")
    new_pg=$(ssh "$new" "psql --version 2>/dev/null | grep -oE '[0-9]+' | head -1 || true")
    if [ -n "$new_pg" ] && [ "$new_pg" -lt "$old_pg" ]; then
        die "$new has Postgres $new_pg but $old has $old_pg; pg_restore can't go backwards"
    fi
    ssh "$new" '. /etc/os-release; [ "$ID" = debian ] && [ "$VERSION_ID" = 13 ]' \
        || { warn "$new isn't Debian 13; provision.sh may need adjusting"; ok=0; }
    local db_mb free_mb
    db_mb=$(echo "SELECT pg_database_size('$DB') / 1048576" | sql "$old")
    free_mb=$(ssh "$new" "df -m --output=avail / | tail -1")
    echo "database: ${db_mb} MB; free on $new: ${free_mb} MB"
    [ "$free_mb" -gt $((db_mb * 4)) ] \
        || { warn "$new needs about $((db_mb * 4)) MB free (three copies during the switch, plus room)"; ok=0; }

    bold "dns"
    local ns ttl
    ns=$(authoritative_ns)
    for d in $DOMAINS; do
        echo "$d -> $(resolve "$d" "$ns") (authoritative), $(resolve "$d" 8.8.8.8) (Google)"
    done
    ttl=$(dig +noall +answer "@$ns" "$FIRST_DOMAIN" A | awk '{print $2}' | head -1)
    echo "TTL of $FIRST_DOMAIN: ${ttl}s; $old is $(host_ip "$old"), $new is $(host_ip "$new")"
    [ "${ttl:-99999}" -le 300 ] \
        || warn "lower the TTL to 60 a day before cutover, or browsers may keep using $old for up to ${ttl}s"
    [ "$ok" = 1 ] && echo "looks good" || true
}

# --- copying -----------------------------------------------------------------

copy_env() {
    local old=$1 new=$2 th
    th=$(test_host "$new")
    ssh "$old" "sudo cat /etc/flightloggin/env" | ssh "$new" "sudo tee /etc/flightloggin/env.new >/dev/null"
    # same SECRET_KEY, email and backup settings as OLD, so nobody gets logged
    # out; also allow NEW's own test hostname
    as_root "$new" <<EOF
cd /etc/flightloggin
grep -q '^DJANGO_ALLOWED_HOSTS=.*$th' env.new || sed -i -E 's/^(DJANGO_ALLOWED_HOSTS=.*)/\1,$th/' env.new
grep -q '^DJANGO_CSRF_TRUSTED_ORIGINS=.*$th' env.new || sed -i -E 's#^(DJANGO_CSRF_TRUSTED_ORIGINS=.*)#\1,https://$th#' env.new
chown root:flightloggin env.new && chmod 640 env.new && mv env.new env
EOF
}

# copy the database from OLD into $INCOMING on NEW, check it, then swap it in
sync_data() {
    local old=$1 new=$2 strict=$3 start
    bold "copying the database ($old -> $new)"
    start=$(date +%s)
    as_root "$new" <<EOF
sudo -u postgres dropdb --if-exists $INCOMING
sudo -u postgres createdb -O flightloggin $INCOMING
EOF
    # uncompressed dump (fast on a small CPU), compressed with zstd for the trip
    ssh "$old" "sudo -u postgres pg_dump --format=custom --compress=0 $DB | zstd -q -1 -T0" \
        | ssh "$new" "zstd -q -d | sudo -u postgres pg_restore --exit-on-error --dbname=$INCOMING"
    echo "copied in $(elapsed "$start")"
    ssh "$new" "sudo -u postgres vacuumdb --quiet --analyze-only $INCOMING"
    echo "analyzed in $(elapsed "$start")"

    verify "$old" "$new" "$strict"
    swap_in "$new"
    copy_uploads "$old" "$new"
    echo "total: $(elapsed "$start")"
}

fingerprint() {  # host dbname
    {
        cat <<'EOF'
SELECT 'rows ' || c.relname || ' ' || (xpath('/row/n/text()', query_to_xml(
           format('SELECT count(*) AS n FROM %I.%I', n.nspname, c.relname),
           false, true, '')))[1]::text
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE c.relkind IN ('r', 'p') AND n.nspname = 'public'
ORDER BY c.relname;
SELECT 'seq ' || sequencename || ' ' || coalesce(last_value, 0)
FROM pg_sequences WHERE schemaname = 'public' ORDER BY sequencename;
EOF
        for t in $HASHED_TABLES; do
            echo "SELECT 'hash $t ' || coalesce(sum(('x' || left(md5(t::text), 15))::bit(60)::bigint::numeric), 0) FROM $t t;"
        done
    } | sql "$1" "$2"
}

verify() {
    local old=$1 new=$2 strict=$3 dir
    bold "verifying the copy (row counts of every table, contents of user data)"
    dir=$(mktemp -d)
    fingerprint "$old" "$DB" > "$dir/old" & local p1=$!
    fingerprint "$new" "$INCOMING" > "$dir/new" & local p2=$!
    wait "$p1" && wait "$p2" || die "couldn't fingerprint the databases"
    if diff "$dir/old" "$dir/new" > "$dir/diff"; then
        echo "identical: $(grep -c '^rows' "$dir/old") tables, $(grep -c '^seq' "$dir/old") sequences, $(grep -c '^hash' "$dir/old") content hashes"
    elif [ "$strict" = strict ]; then
        cat "$dir/diff"
        die "the copy on $new doesn't match $old (differences above). $new wasn't switched over. Edits on $old are still paused: rerun cutover, or run 'deploy/migrate.sh abort $old' to resume."
    else
        echo "differences (expected while $old is still taking edits):"
        sed -n 's/^[<>] //p' "$dir/diff" | awk '{print "  " $1, $2}' | sort -u | head -20
    fi
    rm -rf "$dir"
}

swap_in() {  # make $INCOMING the live database on a host
    bold "switching $1 to the new copy"
    as_root "$1" <<EOF
systemctl stop flightloggin 2>/dev/null || true
end_sessions() {
    sudo -u postgres psql -XAtq -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '\$1' AND pid <> pg_backend_pid()" >/dev/null
}
sudo -u postgres dropdb --if-exists $PREVIOUS
if sudo -u postgres psql -XAtq -c "SELECT 1 FROM pg_database WHERE datname = '$DB'" | grep -q 1; then
    end_sessions $DB
    sudo -u postgres psql -XAtq -c "ALTER DATABASE $DB RENAME TO $PREVIOUS"
fi
end_sessions $INCOMING
sudo -u postgres psql -XAtq -c "ALTER DATABASE $INCOMING RENAME TO $DB"
# this server now has the authoritative copy, so it takes edits
rm -f $READ_ONLY_FLAG
if [ -e $APP_HOME/app ]; then systemctl start flightloggin; fi
echo "done (the replaced copy is kept as $PREVIOUS until the next sync)"
EOF
}

copy_uploads() {
    bold "copying uploaded logbook files"
    ssh "$1" "sudo tar -C $APP_HOME/uploads -cf - . | zstd -q -1" \
        | ssh "$2" "zstd -q -d | sudo tar -C $APP_HOME/uploads -xf - --no-same-owner && sudo chown -R flightloggin:flightloggin $APP_HOME/uploads"
    echo "$(ssh "$2" "sudo find $APP_HOME/uploads -type f | wc -l") files on $2"
}

wait_for_site() {  # host url-host
    local ip code want=200
    ip=$(host_ip "$1")
    # www. names redirect to the bare name (flightloggin-caddyfile)
    case "$2" in www.*) want=301 ;; esac
    for _ in $(seq 60); do
        code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 --resolve "$2:443:$ip" "https://$2/" || true)
        [ "$code" = "$want" ] && { echo "https://$2/ on $1: $code"; return 0; }
        sleep 3
    done
    die "https://$2/ on $1 returned $code"
}

# --- commands ----------------------------------------------------------------

cmd_prepare() {
    need_args prepare "$@"; local old=$2 new=$3 th rev
    cmd_check "$@"
    th=$(test_host "$new"); rev=$(revision "$old")
    confirm "This sets up $new from scratch and copies $old's data onto it ($old isn't changed)."

    bold "provisioning $new"
    ssh "$new" "sudo SITES='$th' bash -s" < deploy/provision.sh
    copy_env "$old" "$new"
    sync_data "$old" "$new" loose
    bold "deploying $rev (the revision $old runs) to $new"
    FL_HOST="$new" deploy/deploy.sh "$rev"
    wait_for_site "$new" "$th"

    bold "ready"
    cat <<EOF
$new is running a copy of $old's data as of a few minutes ago:
    https://$th/
Click around and log in to check it. Changes you make there will be thrown
away at cutover. To time the copy again: deploy/migrate.sh sync $old $new
When ready: deploy/migrate.sh cutover $old $new
EOF
}

cmd_sync() {
    need_args sync "$@"
    [ "$(revision "$2")" = "$(revision "$3")" ] || die "$2 and $3 run different revisions; run prepare first"
    sync_data "$2" "$3" loose
}

pause_edits() {
    as_root "$1" <<EOF
# stop scheduled jobs and wait for any running one to finish
systemctl stop 'flightloggin-*.timer'
while systemctl list-units 'flightloggin-*.service' --state=active,activating --no-legend --plain \
        | awk '{print \$1}' | grep -vx flightloggin.service | grep -q .; do
    echo "waiting for a scheduled job to finish..."; sleep 5
done
touch $READ_ONLY_FLAG
# the database itself refuses writes too, so nothing can slip in after the dump
sudo -u postgres psql -XAtq -c "ALTER DATABASE $DB SET default_transaction_read_only = on"
sudo -u postgres psql -XAtq -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '$DB' AND pid <> pg_backend_pid()" >/dev/null
EOF
}

resume_edits() {
    as_root "$1" <<EOF
sudo -u postgres psql -XAtq -c "ALTER DATABASE $DB RESET default_transaction_read_only"
sudo -u postgres psql -XAtq -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '$DB' AND pid <> pg_backend_pid()" >/dev/null
rm -f $READ_ONLY_FLAG
for t in \$(systemctl list-unit-files 'flightloggin-*.timer' --state=enabled --no-legend | awk '{print \$1}'); do
    systemctl start "\$t"
done
EOF
}

cmd_cutover() {
    need_args cutover "$@"; local old=$2 new=$3 th new_ip ns pause_start
    th=$(test_host "$new"); new_ip=$(host_ip "$new"); ns=$(authoritative_ns)

    bold "preflight"
    [ "$(revision "$old")" = "$(revision "$new")" ] \
        || die "$old runs $(revision "$old") but $new runs $(revision "$new"); deploy the same revision to both"
    [ "$(resolve "$FIRST_DOMAIN" "$ns")" != "$new_ip" ] \
        || die "$FIRST_DOMAIN already points at $new"
    wait_for_site "$new" "$th"
    cmd_check "$@"

    bold "giving $new $old's certificates and settings (users don't notice this)"
    ssh "$old" "sudo tar -C $CADDY_DATA -cf - ." \
        | ssh "$new" "sudo mkdir -p $CADDY_DATA && sudo tar -C $CADDY_DATA -xf - --no-same-owner && sudo chown -R caddy:caddy /var/lib/caddy/.local"
    copy_env "$old" "$new"
    ssh "$new" "sudo SITES='$DOMAINS $th' bash -s" < deploy/provision.sh > /dev/null
    for d in $DOMAINS; do wait_for_site "$new" "$d"; done

    confirm "Next: edits on $old are paused (it stays readable) while the data is copied and checked. Run 'deploy/migrate.sh abort $old' if you need to back out."
    pause_start=$(date +%s)
    bold "pausing edits on $old"
    pause_edits "$old"
    sync_data "$old" "$new" strict

    bold "turning on scheduled jobs on $new"
    as_root "$new" <<'EOF'
for t in /etc/systemd/system/flightloggin-*.timer; do systemctl enable --now "$(basename "$t")" >/dev/null; done
systemctl list-timers 'flightloggin-*' --no-pager | head -n -3
EOF
    [ "$(echo 'SHOW default_transaction_read_only' | sql "$new")" = off ] || die "$new's database is read-only"

    bold "point DNS at $new"
    cat <<EOF
$new now has every flight, and edits on $old have been paused for $(elapsed "$pause_start").
At your DNS provider, change the A record for $FIRST_DOMAIN to:

    $new_ip

(www is a CNAME of it, so it follows.) Until DNS moves, visitors still see
$old with the "moving" banner, and can read but not edit.
EOF
    if [ "${4:-}" = --no-dns ]; then
        echo
        echo "Stopping here (--no-dns). After changing DNS: deploy/migrate.sh dns $old $new"
        echo "To back out instead:     deploy/migrate.sh abort $old"
        return
    fi
    read -r -p "Press Enter once you've saved the DNS change..." _ </dev/tty
    cmd_dns dns "$old" "$new"
}

cmd_dns() {
    need_args dns "$@"; local old=$2 new=$3 new_ip ns
    new_ip=$(host_ip "$new"); ns=$(authoritative_ns)
    bold "waiting for DNS to point $FIRST_DOMAIN at $new_ip"
    for r in "$ns" 8.8.8.8 1.1.1.1; do
        until [ "$(resolve "$FIRST_DOMAIN" "$r")" = "$new_ip" ]; do
            printf '  %s still says %s\n' "$r" "$(resolve "$FIRST_DOMAIN" "$r")"; sleep 10
        done
        echo "  $r -> $new_ip"
    done
    wait_for_site "$new" "$FIRST_DOMAIN"

    bold "done"
    cat <<EOF
$new is live. $old stays read-only for anyone whose DNS is still cached.
  1. Set PROD_HOST="$new" in deploy/config.sh and commit it.
  2. In a day or so: deploy/migrate.sh finish $old
EOF
}

cmd_abort() {
    [ "$#" -ge 2 ] || die "usage: deploy/migrate.sh abort OLD"
    local old=$2 old_ip ns
    old_ip=$(host_ip "$old"); ns=$(authoritative_ns)
    if [ "$(resolve "$FIRST_DOMAIN" "$ns")" != "$old_ip" ] && [ "${3:-}" != --force ]; then
        die "$FIRST_DOMAIN no longer points at $old, so the new server is live; resuming edits on $old would split users across two databases. (--force overrides.)"
    fi
    resume_edits "$old"
    echo "edits resumed on $old; scheduled jobs restarted"
}

cmd_finish() {
    [ "$#" -ge 2 ] || die "usage: deploy/migrate.sh finish OLD"
    local old=$2 old_ip
    old_ip=$(host_ip "$old")
    for r in "$(authoritative_ns)" 8.8.8.8 1.1.1.1; do
        [ "$(resolve "$FIRST_DOMAIN" "$r")" != "$old_ip" ] || die "$r still sends $FIRST_DOMAIN to $old"
    done
    confirm "This stops the app, web server and scheduled jobs on $old (its data stays on disk)."
    as_root "$old" <<'EOF'
for t in $(systemctl list-unit-files 'flightloggin-*.timer' --no-legend | awk '{print $1}'); do
    systemctl disable --now "$t"
done
systemctl disable --now flightloggin caddy
echo "stopped"
EOF
    echo "Once you're happy with the new server, delete $old at its provider."
}

cmd_status() {
    [ "$#" -ge 2 ] || die "usage: deploy/migrate.sh status HOST..."
    shift
    for h in "$@"; do
        bold "$h ($(host_ip "$h"))"
        as_root "$h" <<EOF
echo "revision:   \$(cat $APP_HOME/app/REVISION 2>/dev/null || echo none)"
echo "app:        \$(systemctl is-active flightloggin)"
echo "sites:      \$(grep -E '^[^ #].*\{' /etc/caddy/Caddyfile | tr -d '{' | xargs)"
echo "edits:      \$([ -f $READ_ONLY_FLAG ] && echo PAUSED || echo allowed)"
echo "db r/o:     \$(sudo -u postgres psql -XAtq -d $DB -c 'SHOW default_transaction_read_only')"
echo "timers on:  \$(systemctl list-units 'flightloggin-*.timer' --state=active --no-legend --plain | wc -l)"
echo "last dump:  \$(ls -1t /var/backups/flightloggin/*.dump 2>/dev/null | head -1)"
EOF
    done
}

# when sourced (by deploy/cutover-from-do.sh) just define the functions
[ "${BASH_SOURCE[0]}" = "$0" ] || return 0

[ "$#" -ge 1 ] || { sed -n '2,18p' "$0" | sed 's/^# \{0,1\}//'; exit 1; }
case "$1" in
    check|prepare|sync|cutover|dns|abort|finish|status) "cmd_$1" "$@" ;;
    *) die "unknown command: $1" ;;
esac
