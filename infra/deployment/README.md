# Deployment

Sprint 0 provides local Docker Compose only. Production hosting is a Sprint 10 decision.

Requirements to carry into that decision (blueprint 21, 22, 24):
- Managed PostgreSQL with automated backups and a tested restore.
- Managed Redis; private S3-compatible object storage with encryption at rest.
- Secrets from a secret manager, never baked into images. `APP_ENV=production` refuses weak secrets.
- TLS everywhere; HttpOnly/Secure/SameSite cookies if cookie sessions are chosen.
- Data residency: decide whether Indian and US customer data need separate regions.
- Error monitoring, uptime checks, job-failure alerts; 99.5% monthly availability target.
