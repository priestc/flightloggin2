# Moving flightlogg.in off DigitalOcean (one time)

`deploy/cutover-from-do.sh` moves the live site from the old DigitalOcean
server (Python 2 / Postgres 9.1) to the Google VM. Later moves use
`deploy/migrate.sh` instead (see `deploy/MIGRATING.md`).

Rehearsals measured about **17 minutes** of paused edits: 6 to dump, 6½ to
convert and restore, 2½ to verify, 1½ for the schema and uploads. The site
stays readable throughout, with a banner explaining the pause.

## When

The quietest time is **4–6 am Chicago time**, and Saturday has the fewest
edits. Avoid the 1st, 7th, 14th and 21st, when backup emails go out.

## The day before

- [ ] In Route 53 (Hosted zones → flightlogg.in), set the TTL of the
      `flightlogg.in` A record to **60**.
- [ ] `deploy/cutover-from-do.sh install-pause`: installs the pause switch
      on DigitalOcean. It has no effect until cutover, and it tests itself
      with a request only it sends.
- [ ] `deploy/cutover-from-do.sh check`: everything should look normal, and
      the TTL should now show 60s.

## On the night (about 30 minutes)

1. `deploy/cutover-from-do.sh check`
2. `deploy/cutover-from-do.sh cutover`, then type `yes` when asked. It:
   - pauses edits on DigitalOcean: saves get a "back in a few minutes" page,
     the database goes read-only, and the old cron jobs are commented out so
     backup emails aren't sent twice;
   - copies the database, converts it to PostGIS 3, and compares every
     table, sequence, index and user-data hash with DigitalOcean. **If
     anything differs it stops**, and nothing goes live;
   - upgrades the schema, copies uploads, and turns on the VM's scheduled
     jobs.
3. In Route 53, change the `flightlogg.in` A record to the IP it prints
   (35.209.129.93). Leave `me` and `stats` alone.
4. `deploy/cutover-from-do.sh dns`: waits for DNS, turns on HTTPS for
   flightlogg.in on the VM (Caddy gets a certificate in seconds), and checks
   the site.

Everyone has to sign in again once, because sessions aren't copied.

**Backing out:** before step 3, `deploy/cutover-from-do.sh abort` resumes
edits and cron on DigitalOcean and turns the VM's emails back off. After
DNS has moved, don't abort. Fix forward on the VM instead: DigitalOcean
still has everything up to the pause.

## Afterwards

- [ ] Browse flightlogg.in and log in. Check that new flights save.
- [ ] Next morning: the nightly backup appears in `gs://flightloggin-backups/db/`.
- [ ] After a day: set the TTL back to 300 or more.
- [ ] After a week: shut down the DigitalOcean droplet. me.flightlogg.in
      and stats.flightlogg.in go with it, unless multiexplorer has moved
      by then.
