# Deployment

- **Pilot (now):** one Linux server with Docker Compose, automatic HTTPS, ClamAV, nightly
  backups, scripted deploy and rollback. Follow [pilot-deployment.md](pilot-deployment.md).
  Design: ADR 0021.
- **Backups and restore:** [backup-and-restore.md](backup-and-restore.md) (ADR 0019).
- **Local development:** `docker-compose.yml` (`make up`); not for production.

Requirements carried forward for after the pilot (blueprint 21, 22, 24):
- Managed PostgreSQL with automated backups and point-in-time recovery.
- Private S3-compatible object storage with encryption at rest (security review F-2).
- Secrets from a secret manager, never baked into images. `APP_ENV=production` refuses weak secrets.
- Data residency: decide whether Indian and US customer data need separate regions.
- 99.5 % monthly availability target, with an outside uptime check.
