# Deployment

## Quick Start (Docker Compose)

1. Copy `.env.example` to `.env` and set strong `SECRET_KEY`, `JWT_SECRET_KEY`, and integration keys.
2. Start services:
   ```bash
   docker compose up -d --build
   ```
3. Run migrations and seed starter data:
   ```bash
   docker compose exec api alembic upgrade head
   docker compose exec api python scripts/seed_database.py
   ```
4. Check health:
   ```bash
   curl http://127.0.0.1:8000/health/live
   curl http://127.0.0.1:8000/health/ready
   ```
5. Put `deploy/nginx/api.conf` in front of port `8000` with TLS certificates for `https://api.yourdomain.com`.
6. Stop services:
   ```bash
   docker compose down
   ```

## Password Recovery Email

Password reset and verification emails are delivered through SMTP in production.
Set `EMAIL_PROVIDER=smtp`, `EMAIL_FROM`, and `EMAIL_SMTP_HOST`. Configure either
STARTTLS (`EMAIL_SMTP_USE_TLS=true`, typically port 587) or SSL
(`EMAIL_SMTP_USE_SSL=true`, typically port 465). If the SMTP server requires
authentication, provide both `EMAIL_SMTP_USERNAME` and `EMAIL_SMTP_PASSWORD`.
Keep credentials in the deployment environment, not source control. The local
`dev_capture` provider remains available outside production for tests and development.

## Admin Dashboard

The HTML dashboard is available at `/admin`; its data and actions use the protected
`/api/v1/admin` API. After migrations, set `ADMIN_PASSWORD` to a unique password
of at least 16 characters and run `python scripts/bootstrap_admin.py` to create
the `super_admin` account. `ADMIN_EMAIL` is optional and is only the account's
internal login identifier; password recovery by email is disabled for super-admins.
The dashboard login name defaults to `admin`. Do not use `123` or commit admin
credentials. Keep `ADMIN_PASSWORD` in the deployment environment; changing it
and rerunning the bootstrap script rotates the database password hash.
