# Deploy (test server, BDMS) — https://leadscs.bizentrix.com

Repo: https://github.com/Harsha0304/LEADS.git · branch `main` · build with the **root `Dockerfile`** · container port **8000**.
One container serves the website and the API on the same domain (no CORS needed).

## Environment variables to set in BDMS
| Name | Value |
|---|---|
| `DJANGO_SECRET_KEY` | long random string (`python -c "import secrets;print(secrets.token_urlsafe(60))"`) |
| `DJANGO_DEBUG` | `0` |
| `DJANGO_ALLOWED_HOSTS` | `leadscs.bizentrix.com` |
| `CSRF_TRUSTED_ORIGINS` | `https://leadscs.bizentrix.com` |
| `CORS_ALLOWED_ORIGINS` | `https://leadscs.bizentrix.com` |
| `DATABASE_URL` | `postgres://USER:PASS@HOST:5432/leads` (use Postgres; SQLite inside a container is lost on redeploy) |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | first admin login (password 12+ chars). Created on first start only |
| `FIELD_ENCRYPTION_KEY` | optional but recommended: output of `python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"` |
| `DJANGO_SSL_REDIRECT` | `1` if BDMS/proxy sends `X-Forwarded-Proto: https`; set `0` if health checks hit plain http |

WhatsApp / S3 / Meta / Exotel are NOT env vars: set them in the site under Admin > Integrations.

## Second process (automations)
Run the same image with command `python manage.py run_automations --loop` (first-contact alerts, follow-up reminders, nudges).

## After it is up
Open https://leadscs.bizentrix.com, sign in with ADMIN_EMAIL, go to Integrations, set "Public https address" to the same URL.
Health check path: `/api/auth/me/` returns 401 when the app is alive.

## BDMS layout (important)
BDMS serves the folder `web/` at the repo root with nginx and proxies the API to Django. Because the server's npm is too old to build,
`web/` holds the **pre-built** site and the source lives in `webapp/`. After changing the website:

    cd webapp && npm ci && npm run build && cd .. && rm -rf web && cp -r webapp/dist web

then commit `web/` and redeploy in BDMS.
