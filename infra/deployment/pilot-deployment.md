# Pilot deployment guide

Design: ADR 0021. For: whoever sets up and looks after the Azra SolarOps pilot server. Every
command below is run on the server, in the repository folder, by a user who can run Docker.

The pilot runs on **one Linux server** with Docker. That keeps cost and moving parts low while a
few customers use the platform under supervision. Moving to managed database and storage
services later needs no code change (see "After the pilot").

## 1. What you need from Azra first

| Item | Why | Example |
| --- | --- | --- |
| A server (VM) with Ubuntu 24.04 LTS, 4 vCPU, **8 GB RAM**, 100 GB SSD | ClamAV alone needs 3–4 GB of memory | any reputable cloud provider; region chosen for data residency (India customers → an Indian region) |
| A domain name for the app, with access to its DNS | for the HTTPS certificate | `solarops.azrarenewable.com` (Azra chooses) |
| An SMTP account for sending email | invitations, password resets, alerts | the company mail provider or a transactional email service |
| Off-site storage for backup copies, in a different account or region | so a lost server does not lose the backups | an S3-compatible bucket |
| Names and emails of the Azra platform admins | to grant admin rights after the first deploy | — |
| Who receives system alerts | `ALERT_EMAILS` | — |

The hosting provider and the domain decide where customer data lives. Azra should confirm with
pilot customers whether their contracts require data to stay in India (or the US).

## 2. Prepare the server (once)

1. Create the VM, add your SSH key, and turn on the provider's automatic disk snapshots (daily,
   keep 7) if offered.
2. Firewall (provider firewall or `ufw`): allow **only** 22 (SSH, ideally from Azra's office
   address only), 80 and 443. Nothing else needs to be reachable.
3. Install Docker Engine and the compose plugin from Docker's official instructions for Ubuntu,
   and `git`.
4. Point the domain's DNS `A` (and `AAAA` if the server has IPv6) record at the server's address.
   Wait until `dig +short <domain>` shows it.
5. Clone the repository: `git clone https://github.com/zarenewables-tech/azra-solarops.git`
   (a read-only deploy key is enough) and `cd azra-solarops`.

## 3. Configure (once)

```bash
cp infra/deployment/production.env.example .env.production
chmod 600 .env.production
nano .env.production
```

Fill in every value marked REQUIRED. Generate `SECRET_KEY` and `POSTGRES_PASSWORD` with the
command shown in the file; keep a copy in Azra's password manager (losing `SECRET_KEY` signs
everyone out and resets two-step sign-in; losing `POSTGRES_PASSWORD` complicates restores).
The API refuses to start if `SECRET_KEY` is weak, cookies are not secure, or CORS allows `*`.

## 4. First deploy

```bash
git checkout main && git pull
./infra/deployment/deploy.sh
./infra/deployment/smoke-test.sh <domain>
```

`deploy.sh` builds the images, starts everything, waits until each service is healthy and
records the version. The first start takes a few minutes while Caddy gets the HTTPS certificate
and ClamAV loads its signatures. `smoke-test.sh` checks from the outside that HTTPS works, HTTP
redirects to HTTPS, the database, Redis and ClamAV answer, the security headers are present and
the API documentation is off. It changes nothing and can be run any time.

### Grant the Azra platform admins

One Azra admin signs up on the site, which creates Azra's own organisation, and invites the
other admin from **Team**. When both accounts exist, grant them platform admin rights:

```bash
AZRA_VERSION=$(cat .azra-version) docker compose --env-file .env.production \
  -f docker-compose.prod.yml exec api python -m azra_api.cli grant-platform-admin name@example.com
```

Each admin then signs in, opens **My account** and turns on **two-step sign-in**; Azra admin
pages stay locked until they do. Keep the recovery codes in the password manager.

### Customer organisations

Each pilot customer's owner signs up on the site (this creates their organisation) and then
invites their own team. When the pilot customers are in, set `ALLOW_SELF_SIGNUP=false` in
`.env.production` and run `deploy.sh` again so strangers cannot create accounts; switch it back
on when the next customer joins.

## 5. Every release

```bash
git pull
./infra/deployment/deploy.sh
./infra/deployment/smoke-test.sh <domain>
```

Deploy outside the customers' working hours where possible. `deploy.sh` first backs up the
database and files with the running version, then starts the new one; the API applies any
database migration as it starts. Announce releases with migrations to pilot users a day ahead.

## 6. Rollback plan

When a release misbehaves:

1. **Roll back the code**: `./infra/deployment/rollback.sh` returns to the version before the
   last deploy (or `rollback.sh <version>` for an older one still on the server). It backs up
   first. If the bad release changed the database, the script says so and asks you to type
   `undo migrations`: undoing a migration can remove data entered since the deploy in the new
   columns or tables only. Then run the smoke test.
2. **If data is damaged** (rare), restore the backup that `deploy.sh` took just before the
   release, following "Real restore" in `backup-and-restore.md`. Tell affected customers what
   period of work must be re-entered.
3. Record what happened, the time, and the fix in the operations log; add a test so the defect
   cannot return.

Issued documents, calculation runs and audit records are never edited by the software; the
backup and restore drill check them.

## 7. Backups and the off-site copy

- The `backup` service writes a full backup every night at 01:30 server time into
  `AZRA_BACKUP_DIR` and deletes copies older than `BACKUP_RETENTION_DAYS` (30).
- **Copy each night's backup off the server** (different account or region), for example with
  `rclone sync ./backups remote:azra-solarops-backups` from a daily cron job at 03:00. Without
  this, losing the server loses the backups too.
- Once a month run the restore drill and keep its report:

```bash
AZRA_VERSION=$(cat .azra-version) docker compose --env-file .env.production \
  -f docker-compose.prod.yml run --rm --no-deps backup python -m azra_api.cli restore-drill
```

## 8. Monitoring and uptime

- The `monitor` service checks the database, Redis, ClamAV, workers, stuck or failed jobs and new
  errors every 5 minutes and emails `ALERT_EMAILS` (ADR 0019). Platform admins also see **System
  health (Azra)** in the app.
- The monitor cannot report that the whole server is down. Add an **outside uptime check** with
  any uptime-monitoring service: check `https://<domain>/api/v1/health/ready` every 5 minutes
  and alert the same people. Target availability: 99.5 % per month (blueprint 24).
- Server housekeeping: keep at least 20 % free disk (`df -h`); apply Ubuntu security updates
  monthly (`sudo apt update && sudo apt upgrade`, then reboot in the release window); prune old
  images after a successful release (`docker image prune`), keeping the last two versions for
  rollback.

## 9. Support plan for the pilot

| Topic | Plan (Azra to confirm names and hours) |
| --- | --- |
| How customers report a problem | one support email address, monitored by named Azra staff |
| Hours | Azra business hours (IST), with a named person for US customers if any |
| First response | within 4 business hours; the problem is acknowledged and logged |
| Severity 1 (no one can sign in, data at risk) | the on-duty admin checks System health and the server at once; rollback if a release caused it; customers told within 1 hour |
| Severity 2 (a feature broken, workaround exists) | fix in the next release, normally within 2 business days |
| Lost phone and recovery codes (two-step sign-in) | Azra verifies the person by a known phone number or in person before an admin resets it; never on email request alone |
| Engineering questions about results | answered by an Azra engineer, not by support staff; the app is an aid, the engineer of record decides |
| Security incidents | follow the security review's contacts; rotate secrets; inform affected customers as contracts and law require |

## After the pilot

- Move the database to a managed PostgreSQL 17 service with point-in-time recovery, and files to
  private S3-compatible storage (security review F-2), when customer numbers justify it.
- Independent penetration test before paid launch (`docs/security/penetration-test-plan.md`).
