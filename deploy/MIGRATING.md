# Moving FlightLoggin' to a new server

`deploy/migrate.sh` moves the site between two servers built by
`deploy/provision.sh`. During the move the site stays readable the whole
time, and edits are paused only while the final copy is made and checked
(`migrate.sh sync` measures how long that takes ahead of time).
No flight data can be lost: the old database is made read-only before its
last dump, and the copy is compared table by table before anything switches.

## What the new server needs

- Debian 13 with ssh access, as a user who can `sudo` without a password.
- At least 1 GB of RAM (provision.sh adds 2 GB of swap) and about 4x the
  database size free on disk.
- Ports 80 and 443 open to the internet.
- An ssh alias in `~/.ssh/config`, e.g.
  ```
  Host flightloggin-newhost
      HostName 203.0.113.7
      User debian
  ```

Off Google Cloud, the nightly backup can't upload to the Cloud Storage
bucket (there's no `gcloud`). Either install and authorize the gcloud CLI on
the new server, or change the upload lines in `/usr/local/sbin/flightloggin-backup`
(written by provision.sh). Dumps are always kept locally either way.

## Steps

Below, OLD is the current server's ssh alias (see `PROD_HOST` in
`deploy/config.sh`) and NEW is the new one's.

1. **A day ahead: lower the DNS TTL.** DNS is hosted at Namecheap (free
   BasicDNS): Domain List → flightlogg.in → Advanced DNS. Set the TTL of
   the `@` A record to 1 min. Otherwise some visitors keep going to OLD for
   as long as the old TTL.

2. **Check.** Changes nothing.
   ```
   deploy/migrate.sh check OLD NEW
   ```

3. **Prepare.** Builds NEW, copies OLD's settings (same secret key, so nobody
   is logged out), database and uploaded files, and deploys the same code
   revision OLD runs. OLD keeps serving normally.
   ```
   deploy/migrate.sh prepare OLD NEW
   ```
   It prints a test address like `https://203-0-113-7.sslip.io/`. Log in
   there and click around. Anything you change on NEW is thrown away later.

4. **Rehearse (optional).** Re-copies everything and reports how long it
   took. That's roughly how long edits will be paused at cutover.
   ```
   deploy/migrate.sh sync OLD NEW
   ```

5. **Cut over.**
   ```
   deploy/migrate.sh cutover OLD NEW
   ```
   1. Checks both servers run the same revision and that NEW works.
   2. Copies OLD's HTTPS certificates to NEW, so NEW can serve
      `flightlogg.in` the moment DNS points at it.
   3. Asks you to confirm, then pauses edits on OLD. Pages show a "moving"
      banner and saving anything returns "back in a few minutes". OLD's
      database is also set read-only, so nothing can be written after the
      final dump. Scheduled jobs stop.
   4. Copies the database and uploads to NEW and compares every table's row
      count, every sequence, and a hash of every row of the user-data tables.
      **If anything differs it stops**, and NEW doesn't go live.
   5. Turns on NEW's scheduled jobs (backup emails, stats, nightly dump).
   6. Tells you the IP to put in the `@` A record (Namecheap → Advanced DNS),
      waits until Namecheap's nameservers, Google and Cloudflare DNS all
      return it, and checks the site loads. `cutover --no-dns` stops before
      this step; run `deploy/migrate.sh dns OLD NEW` once you've changed it.

   If something goes wrong **before you change DNS**:
   ```
   deploy/migrate.sh abort OLD
   ```
   That turns edits back on at OLD. Nothing has changed for users except the
   paused edits. Once DNS has moved, `abort` refuses to run, because resuming
   OLD then would split users between two databases.

6. **Afterwards.**
   - Set `PROD_HOST` in `deploy/config.sh` to NEW, and commit.
   - Put the DNS TTL back up (e.g. 3600) after a day.
   - After a day or so, once nobody's DNS still points at OLD:
     ```
     deploy/migrate.sh finish OLD
     ```
     That stops OLD's app, web server and jobs (data stays on disk). Delete
     the old VM at its provider once you're comfortable.

`deploy/migrate.sh status OLD NEW` shows either server's state at any point:
revision, whether edits are paused, timers, and latest backup.

## Rolling back after DNS has moved

NEW keeps the database it replaced as `logbook_previous` until the next sync,
and OLD still has everything up to the pause. If NEW turns out to be broken
after the switch, the way back is a migration in the other direction,
`deploy/migrate.sh cutover NEW OLD`, which carries the edits made on NEW
back to OLD.
