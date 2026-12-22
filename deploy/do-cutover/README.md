# Moving flightlogg.in off DigitalOcean (one time)

`deploy/cutover-from-do.sh` moves the live site from the old DigitalOcean
server (Python 2 / Postgres 9.1) to the new server named by `PROD_HOST` in
`deploy/config.sh`: a new DigitalOcean droplet, ssh alias `flightloggin-do2`.
Later moves use `deploy/migrate.sh` instead (see `deploy/MIGRATING.md`).

The first attempt (Dec 22 2026) moved to the Google e2-micro VM and was
rolled back the same night: a quarter of a CPU and network disks couldn't
keep up with crawlers. The VM stays as a test server.

## Setting up the new droplet

- [ ] Create a droplet: **Debian 13**, Basic, Regular SSD, **2 GB / 1 CPU**
      ($12/month), in the same region as the old one (SFO), with your ssh
      key. Monitoring on, backups off (the nightly dump goes to Cloud Storage).
- [ ] Add an ssh alias to `~/.ssh/config`:
      ```
      Host flightloggin-do2
          HostName <the droplet's IP>
          User root
      ```
- [ ] `ssh flightloggin-do2 'apt-get update -q && apt-get install -yq sudo'`
      (the scripts call sudo; as root it's a no-op).
- [ ] `deploy/migrate.sh prepare flightloggin-gcp flightloggin-do2`: builds
      the droplet and copies the Google VM's settings (secret key, email,
      Google login), data and code. It prints a test address; log in there.
- [ ] Put the Cloud Storage backup key on the droplet (`deploy/MIGRATING.md`,
      "What the new server needs") and run
      `ssh flightloggin-do2 sudo /usr/local/sbin/flightloggin-backup`.
- [ ] In the Google Cloud console (APIs & Services → Credentials → the OAuth
      client), add `https://<test address>/login/google/callback/` as a
      redirect URI if you want to try Google login on the test address.
- [ ] `deploy/cutover-from-do.sh rehearse`, then `check`.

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
   - upgrades the schema, copies uploads, and turns on the droplet's
     scheduled jobs.
3. In Route 53, change the `flightlogg.in` A record to the IP it prints
   (the droplet's). Leave `me` and `stats` alone.
4. `deploy/cutover-from-do.sh dns`: waits for DNS, turns on HTTPS for
   flightlogg.in on the droplet (Caddy gets a certificate in seconds), and
   checks the site.

Everyone has to sign in again once, because sessions aren't copied.

**Backing out:** before step 3, `deploy/cutover-from-do.sh abort` resumes
edits and cron on DigitalOcean and turns the droplet's emails back off.
After DNS has moved, `abort --force` still works, but only if no edits were
made on the droplet in between (check that before using it, as on Dec 22).

## Afterwards

- [ ] Browse flightlogg.in and log in. Check that new flights save.
- [ ] Next morning: the nightly backup appears in `gs://flightloggin-backups/db/`.
- [ ] After a day: set the TTL back to 300 or more.
- [ ] After a week: shut down the DigitalOcean droplet. me.flightlogg.in
      and stats.flightlogg.in go with it, unless multiexplorer has moved
      by then.
