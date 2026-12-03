# 11 — Running the API on a VPS

Since November 2026 the API runs on one VPS (`162.35.99.77`, Ubuntu) under
Docker Compose, in place of Render and Neon. The website
(`www.thefaithtribe.live`) and the web app (`app.thefaithtribe.live`) stay on
Vercel, and uploaded files stay on Cloudflare R2. Nothing that calls the API
changes: every client already uses `https://api.thefaithtribe.live/api/v1`.

```
                      ┌────────────────────── VPS ───────────────────────┐
 api.thefaithtribe ──▶│ caddy :443 ──▶ web (gunicorn) ──┬──▶ db (Postgres 17)
                      │                                 └──▶ redis ◀── worker (+ beat)
                      └──────────────────────────────────────────────────┘
```

| Service | What it is |
|---|---|
| `caddy` | HTTPS. Gets and renews its own certificates. The only service with ports open (80, 443). |
| `web` | gunicorn, 2 workers × 4 threads. |
| `worker` | Celery worker, queues `default` and `celery`, with beat inside it (`-B`): the schedule in `backend/backend/celery.py`. One process to save memory on a 1.6 GB server, so **never scale it past 1**: each copy would send every scheduled task again. |
| `db` | Postgres 17. Data in the `db-data` volume. |
| `redis` | Cache (db 0) and Celery queue (db 1). |

Files: `deploy/docker-compose.yml`, `deploy/Caddyfile`, `deploy/.env.example`,
`deploy/backup.sh`, `backend/Dockerfile`, `backend/release.sh`. The repository
is checked out at `/srv/faithtribe`. Every command below runs there, with:

```bash
cd /srv/faithtribe
alias dc='docker compose -f deploy/docker-compose.yml'
```

---

## Deploying a change

**Merging to `main` deploys it.** When a merge changes `backend/` or
`deploy/`, the **Deploy API** workflow (`.github/workflows/deploy-api.yml`)
logs in to the server and runs `deploy/deploy.sh`. GitHub emails you if it
fails. A merge that changes only the website or the app does not touch the
server, because Vercel builds those.

To deploy without a merge, use either of these:

- In GitHub, go to **Actions → Deploy API → Run workflow**. This works in the
  GitHub phone app too. Tick **force** to rebuild a commit that is already
  live, for example after changing `deploy/.env`.
- On the server, run `/srv/faithtribe/deploy/deploy.sh`, or
  `deploy.sh force` to force a rebuild.

`deploy.sh` does these steps in order, and stops at the first one that fails:

```bash
git fetch && git merge --ff-only origin/main   # refuses if the server has its own commits
SENTRY_RELEASE=$(git rev-parse --short HEAD) dc build web worker   # tags Sentry errors with the commit
dc run --rm -T web ./release.sh   # migrate + the post-deploy commands
dc up -d                          # replaces only containers whose image changed
dc up -d --force-recreate caddy   # only if deploy/Caddyfile changed
# then waits up to 150 s for web to be healthy and checks that worker runs
```

It keeps the last commit it deployed in `/var/lib/faithtribe/deployed`. If
`main` has not moved since then, it does nothing. A failed deploy does not
update that file, so the next run tries again. Only one deploy runs at a time;
a second one waits for the first to finish. After a successful deploy it
deletes the untagged images the build left behind.

`release.sh` does what `build.sh` did on Render, minus installing packages and
collecting static files (the image does both). It prints the email self-test
at the end.

While `web` is recreated (about 10 seconds), Caddy holds incoming requests and
retries them rather than failing them (`lb_try_duration` in the Caddyfile), so
a deploy makes the app pause, not error.

**Caddy and the Caddyfile:** `dc up -d` does not pick up a new Caddyfile. The
file is mounted on its own, and `git pull` replaces it with a new file the
running container cannot see. So `deploy.sh` recreates Caddy whenever the
Caddyfile changed. Its certificates are kept in the `caddy-data` volume, so
none are fetched again. To check which version is live:

```bash
dc exec caddy cat /etc/caddy/Caddyfile
```

### Automatic deploys

GitHub reaches the server with an SSH key that can do one thing: run
`deploy.sh`.

- **Private half:** stored as the repository secret `DEPLOY_SSH_KEY`, under
  Settings → Secrets and variables → Actions.
- **Public half:** in `/root/.ssh/authorized_keys`, locked to that one
  command:

```
command="/srv/faithtribe/deploy/deploy.sh",restrict ssh-ed25519 AAAA… github-actions-deploy
```

`restrict` turns off a terminal, port forwarding and agent forwarding. The
only word the client can pass is `force`; anything else is refused. So anyone
holding a stolen copy of the key can only deploy what is already on `main`.

The workflow pins the server's host key, so the runner never connects to a
different machine. If the server is rebuilt, the host key changes: copy the new
one into the `HOST_KEY` line of the workflow.

Until `DEPLOY_SSH_KEY` exists, the workflow logs a notice and does nothing.

**To set it up again**, for example on a new server, or to revoke the key and
issue a new one, run these commands on any machine with `gh` logged in:

```bash
ssh-keygen -t ed25519 -N '' -C github-actions-deploy -f deploy_key
gh secret set DEPLOY_SSH_KEY < deploy_key
ssh root@162.35.99.77 "echo 'command=\"/srv/faithtribe/deploy/deploy.sh\",restrict $(cat deploy_key.pub)' >> ~/.ssh/authorized_keys"
rm deploy_key deploy_key.pub
```

To revoke a key, delete its line from `/root/.ssh/authorized_keys`. The line
ends in `github-actions-deploy`.

**InterServer's panel** (my.interserver.net) is for the machine, not the app.
Use it to restart the server, reinstall it, or open the web console when SSH
is locked out (see fail2ban below). It cannot deploy.

## Logs

```bash
dc logs -f web            # requests and errors
dc logs -f worker         # scheduled tasks: "Sending due task" / "succeeded"
dc logs --since 1h caddy  # HTTPS and certificates
```

Logs are capped at 3 × 10 MB per container. A deploy recreates `web` and
`worker`, which empties their logs: read them before redeploying.

```bash
dc logs --since 30m web | grep -iE "error|traceback" -A 15   # errors with the stack
dc logs --since 24h worker | grep -iE "failed|error"         # tasks that failed
tail /var/log/faithtribe-backup.log                          # last night's backup
```

## Log viewer (Dozzle)

**https://api.thefaithtribe.live/logs/** shows the logs of every container on
the server live in the browser, with search, and works on a phone. It is the `logs`
service in `deploy/docker-compose.yml` ([Dozzle](https://dozzle.dev), about
10 MB of memory). Caddy sends `/logs` to it and everything else to Django.

- **Read-only.** Container actions and the shell are off. It cannot restart,
  stop or change anything.
- **Every container**, `cardio-snipe-bot` included (shown since 2026-11-21).
  To limit it to Faith Tribe again, add
  `DOZZLE_FILTER: label=com.docker.compose.project=faithtribe` to the
  service's environment.
- **Login:** user `admin`. The password is not in the repo. It is hashed into
  `deploy/dozzle/users.yml` on the server (git-ignored, mode 600). A session
  lasts 12 hours. Dozzle's session secret is kept in the same folder.

To change the password, or to make the file on a new server:

```bash
cd /srv/faithtribe
install -d -m 700 deploy/dozzle
docker run --rm amir20/dozzle:v11.4.1 generate admin \
  --password 'NEW-PASSWORD' --name 'Faith Tribe admin' > deploy/dozzle/users.yml
chmod 600 deploy/dozzle/users.yml
dc restart logs
```

The login needs this file, so on a new server make it before `dc up -d`.

Like `dc logs`, it only sees what Docker still holds: the newest 30 MB per
container, emptied when a deploy recreates `web` and `worker`. Sentry, below,
keeps the errors.

## Error reports (Sentry)

Sentry project: `faith-tribe/rccg-r63-teens` (Python / Django, data held in
the EU). It gets:

- **Errors:** every unhandled error in `web` or `worker`, and every
  `logger.error()`. Sentry emails each new problem once and keeps it through
  deploys and restarts.
- **Traces:** 10% of requests in production, every request when `DEBUG` is
  on. `SENTRY_TRACES_SAMPLE_RATE` overrides that (`0` turns tracing off).
- **Logs:** every `logger.warning()` and above, searchable under Explore →
  Logs.

It is set up at the end of `backend/backend/settings.py` and stays off while
`SENTRY_DSN` is empty, so local runs and tests send nothing. The DSN is in
`deploy/.env` on the server. A new value needs the two services recreated,
because a plain restart keeps the old environment:

```bash
dc up -d --force-recreate web worker
```

Each error is tagged with the commit it came from (`release`) when the image is
built with `SENTRY_RELEASE=$(git rev-parse --short HEAD) dc build`, as in
"Deploying a change". An image built without it reports no release.

What is sent, and what is not. Most users are under 18:

- **Sent:** the error, its stack trace with local variables, the URL and
  method, and the environment (`SENTRY_ENVIRONMENT`, default `production`).
- **Not sent:** the user, their IP address, cookies and request bodies
  (`send_default_pii=False`, `max_request_body_size='never'`).
- **Blanked before sending:** email addresses and Nigerian phone numbers
  anywhere in a report, trace or log, including log messages such as
  `'Email failed to %s'` and local variables (`backend/common/sentry.py`,
  shown as `[email]` and `[phone]`). If that ever fails, the report is dropped
  rather than sent unscrubbed. Sentry's own scrubber also blanks variables
  named like passwords, tokens and secrets.
- **Ignored:** `django.security.DisallowedHost`, which bots trigger all day
  and which would use up the quota.

## Disk space

The app itself (code, database volume, backups) is under 300 MB. The rest of
the 39 GB disk is Ubuntu, snaps from the remote desktop, Docker images and two
swap files (`/swapfile` 2 GB, `/home/swapfile` 512 MB; both are used, keep them).

The system journal is capped at 200 MB
(`/etc/systemd/journald.conf.d/size.conf`, set 2026-11-21). Before that it had
grown to 2.7 GB, almost all of it failed SSH logins.

Every `dc build` adds to Docker's build cache and nothing removes it. When the
disk passes about 70%:

```bash
df -h /
docker system df                  # look at "Build Cache"
docker builder prune -f           # safe: running images are untouched
snap list --all | awk '/disabled/{print $1, $3}' \
  | while read n r; do snap remove "$n" --revision="$r"; done   # old snap copies
```

On 2026-11-21 this took the disk from 57% to 47%.

## SSH and fail2ban

Bots try root passwords all day: 22,351 failures on 2026-11-20. Password
logins are left on deliberately, so the user can sign in from anywhere, and
`fail2ban` (installed 2026-11-21) bans the guessers. The rules live in
`/etc/fail2ban/jail.d/faithtribe.local`: 5 failures in 10 minutes means a
1-hour ban, which doubles for each repeat, up to 1 week.

```bash
fail2ban-client status sshd                   # failures and banned addresses
fail2ban-client set sshd unbanip 1.2.3.4      # let an address back in
```

Mistyping the password 5 times bans your own address too. Wait an hour,
connect from another network, or use the provider's web console, which
fail2ban does not touch, and unban yourself there.

Turning password logins off (keys only) would stop the attempts completely:

```bash
printf 'PasswordAuthentication no\nPermitRootLogin prohibit-password\n' \
  > /etc/ssh/sshd_config.d/10-keys-only.conf
sshd -t && systemctl reload ssh
```

This has not been done. Only do it once every place you log in from has a key.

---

## Setting up a new server

1. **Base system.** Ubuntu 22.04 or 24.04, 2 GB RAM at least, root SSH by key.

   ```bash
   apt update && apt -y upgrade
   curl -fsSL https://get.docker.com | sh
   ufw allow 22/tcp && ufw allow 80/tcp && ufw allow 443/tcp && ufw --force enable
   # With under 4 GB RAM, add swap:
   fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
   echo '/swapfile none swap sw 0 0' >> /etc/fstab
   ```

   Port 22 is allowed before the firewall goes on, or the session is cut off.

2. **Code and settings.**

   ```bash
   git clone https://github.com/divinefavourak/rccg-r63-teens.git /srv/faithtribe
   cd /srv/faithtribe
   cp deploy/.env.example deploy/.env && chmod 600 deploy/.env
   nano deploy/.env
   ```

   Read the notes at the top of `.env.example`. Two that bite:
   `SECRET_KEY` must be the one production already uses, or every teen is
   signed out and every reset link dies; and an optional variable with an
   empty value is not the same as an unset one, so leave unused lines
   commented.

3. **DNS.** An A record for the API host pointing at the server, before Caddy
   starts (it needs it to get the certificate).

4. **Database.** Either restore one (next section) or start empty and follow
   [02 — Fresh installation](02-fresh-installation.md).

5. **Start.**

   ```bash
   dc build
   dc up -d db redis
   dc run --rm web ./release.sh
   dc up -d
   ```

6. **Backups.** See [Backups](#backups).

---

## Copying the database from another Postgres (the Neon move)

The dump holds minors' personal data. It stays in `/root` (mode 600), and the
source address goes through an env-file, never the command line.

```bash
umask 077
read -rsp 'Source DATABASE_URL: ' SRC; echo
printf 'PGURL=%s\n' "$SRC" > /root/src.env; unset SRC

# Dump. For Neon use the direct host, not the "-pooler" one: pg_dump through a
# transaction pooler can fail part-way.
docker run --rm --env-file /root/src.env postgres:17-alpine \
  sh -c 'pg_dump --format=custom --no-owner --no-privileges "$PGURL"' \
  > /root/source.dump

# Counts on the source, to compare with after the restore.
docker run --rm --env-file /root/src.env postgres:17-alpine sh -c \
  'psql "$PGURL" -tAc "SELECT count(*) FROM users_user; SELECT count(*) FROM events_eventregistration;"'

# Restore into an empty database (this deletes whatever the VPS database holds).
dc stop web worker
dc exec -T db psql -U faithtribe -d postgres \
  -c 'DROP DATABASE IF EXISTS faithtribe WITH (FORCE);' \
  -c 'CREATE DATABASE faithtribe OWNER faithtribe;'
dc exec -T db pg_restore -U faithtribe -d faithtribe --no-owner --no-privileges --exit-on-error \
  < /root/source.dump

# The same counts here. They must match.
dc exec -T db psql -U faithtribe -d faithtribe -tAc \
  'SELECT count(*) FROM users_user; SELECT count(*) FROM events_eventregistration;'

rm /root/src.env
```

Then `dc run --rm web ./release.sh` and `dc up -d`.

## The cutover from Render and Neon (November 2026)

**Rehearse first**, while Render still serves real traffic, on
`api-new.thefaithtribe.live` (an A record to the VPS):

- In `deploy/.env`, `CADDY_HOSTS=api-new.thefaithtribe.live`, so Caddy does
  not ask for a certificate for `api` while it still points at Render.
- Copy the database as above, `dc run --rm web ./release.sh`, then
  **`dc up -d web caddy` only. Do not start `worker`:** its beat would run the
  reminder sweep on the copy while Render's timer runs it on Neon, and teens
  would get every notification twice.
- Check the worker boots without running anything on a schedule:
  `dc run --rm worker timeout 30 celery -A backend worker -Q default,celery --concurrency 1 -l info`
  should print `ready.`

When the rehearsal is clean:

1. Disable the cron-job.org timer ([10](10-scheduler-without-a-worker.md)).
2. **Suspend the Render service.** From here Neon gets no writes; anything it
   received after the final dump would be lost.
3. Run the copy above again (the final dump), and check the counts match.
4. `dc run --rm web ./release.sh` and `dc up -d` (now including `worker`).
5. At the DNS host, replace the `api` CNAME to Render with an **A record to
   `162.35.99.77`**. (Lower its TTL to 300 a few hours before.)
6. Once `nslookup api.thefaithtribe.live` shows the VPS, set
   `CADDY_HOSTS=api.thefaithtribe.live, api-new.thefaithtribe.live` in
   `deploy/.env` and `dc up -d caddy`. Caddy fetches the certificate within a
   few seconds; then open `https://api.thefaithtribe.live/api/v1/` and run the
   checks below.

Nothing else needs editing: the Squad webhook, the Google OAuth redirect, the
Vercel settings and the `/p/:code` rewrite all name `api.thefaithtribe.live`.
If the Brevo API key has "authorised IPs" switched on, add the VPS address.

**Rollback, first hour only:** point `api` back at the Render CNAME and resume
Render. Anything written on the VPS since the cutover is lost, because Neon
only has what was there before the final dump. After that, fix forward.

**After a week** with no problems: delete the Render service, the cron-job.org
job and the Neon project, remove `api-new` from DNS, and delete the
`CADDY_HOSTS` line from `deploy/.env` (it defaults to `api.thefaithtribe.live`).

### Checks

```bash
dc exec web python manage.py verify_deployment --strict
dc logs --since 10m worker | grep -E 'dispatch_habit_ladder.*succeeded'
```

The second shows the worker collecting the 5-minute reminder sweep, which
proves beat and the worker agree on the queue. Then, in the browser: sign in
on the website and the web app (email and Google), today's devotional, the
Console, an event page, an image from R2, and the app's "Send me a test
notification".

---

## Backups

`deploy/backup.sh` dumps the database every night to `/var/backups/faithtribe`
(root only), checks the dump can be read, and keeps 14 days.

```bash
chmod +x /srv/faithtribe/deploy/backup.sh
/srv/faithtribe/deploy/backup.sh                 # once by hand: it must print "wrote …"
( crontab -l 2>/dev/null; echo '30 2 * * * /srv/faithtribe/deploy/backup.sh >> /var/log/faithtribe-backup.log 2>&1' ) | crontab -
```

**A backup that lives only on this server is lost with it.** Copy each one off
the server to the private R2 bucket with rclone:

```bash
apt -y install rclone
rclone config   # new remote "r2": type s3, provider Cloudflare, the R2 keys,
                # endpoint https://<R2_ACCOUNT_ID>.r2.cloudflarestorage.com
# then add RCLONE_REMOTE=r2:<private bucket>/db-backups before the script in the cron line
```

Use the private bucket (`R2_PRIVATE_BUCKET_NAME`), never the public one.

### Restoring a backup

```bash
dc stop web worker
dc exec -T db psql -U faithtribe -d postgres \
  -c 'DROP DATABASE IF EXISTS faithtribe WITH (FORCE);' \
  -c 'CREATE DATABASE faithtribe OWNER faithtribe;'
dc exec -T db pg_restore -U faithtribe -d faithtribe --no-owner --no-privileges --exit-on-error \
  < /var/backups/faithtribe/faithtribe-YYYYMMDD-HHMM.dump
dc up -d
```

Read [08 — Rollback](08-rollback.md) first: restoring is the last resort, and
anything written after the dump is gone.
