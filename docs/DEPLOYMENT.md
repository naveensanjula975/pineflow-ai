# Deployment

These steps have not been carried out yet. Try them in a staging environment first.

## What to run

| Service | Command | Count |
|---|---|---|
| API | Default command of `apps/api/Dockerfile` | 1 or more |
| Worker | `celery -A app.workers.celery_app worker --concurrency 4` | 1 or more |
| Scheduler | `celery -A app.workers.celery_app beat --schedule /tmp/celerybeat-schedule` | Exactly 1 |
| Web | `production` target of `apps/web/Dockerfile` | 1 or more |

You also need PostgreSQL 17, Redis 8 and a Supabase project for sign-in.

## Steps

1. **Commit the lockfiles.** Without them, builds are not reproducible.
2. **Create the database role.** The app's role must own its tables but must not be a superuser or have
   `BYPASSRLS`, or row-level security has no effect. `infrastructure/docker/init-db.sql` shows the local version.
3. **Set the variables** below. The API refuses to start with unsafe production values.
4. **Build the images.** `NEXT_PUBLIC_*` values are compiled in, so pass them as build arguments:

   ```sh
   docker build -t pineflow-api apps/api
   docker build -t pineflow-web -f apps/web/Dockerfile \
     --build-arg NEXT_PUBLIC_API_URL=https://api.example.com \
     --build-arg NEXT_PUBLIC_SUPABASE_URL=https://PROJECT.supabase.co \
     --build-arg NEXT_PUBLIC_SUPABASE_ANON_KEY=... .
   ```

   Set `NEXT_PUBLIC_API_URL` and `NEXT_PUBLIC_SUPABASE_URL` on the running web container too. Its security
   policy reads them.
5. **Migrate** once per release, before the new API starts: `alembic upgrade head`.
6. **Put a proxy in front** that ends TLS. Start from `infrastructure/nginx/api.conf`. It must keep webhook
   paths out of its logs, because they contain tokens.
7. **Check** `GET /api/v1/health/ready`, then deploy a paper strategy and send a test signal.

## Production variables

| Variable | Value |
|---|---|
| `APP_ENV` | `production` |
| `APP_URL` | The web app's `https://` address; also the only allowed CORS origin |
| `WEBHOOK_PUBLIC_BASE_URL` | The API's `https://` address |
| `DATABASE_URL`, `REDIS_URL` | From your secret manager |
| `SUPABASE_URL` | Your project |
| `AI_PROVIDER`, `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` | `anthropic`, your key, `claude-opus-5-6` |
| `DEMO_MODE` | `false` |
| `ENABLE_TESTNET_TRADING`, `ENABLE_LIVE_TRADING` | `false` |
| `WEBHOOK_IP_ALLOWLIST_ENABLED` | `true`, behind a proxy that sets `X-Forwarded-For` |
| `FORWARDED_ALLOW_IPS` | Your proxy's address |

In Supabase, use asymmetric JWT signing keys, add the web address to the redirect URLs, and set up Google if
you want it.

## Operations

- **Platform administrator:** `UPDATE users SET is_platform_admin = true WHERE email = '…';` This user can use
  the global kill switch.
- **Failed signals:** they appear as `FAILED` in Webhook Logs, with the error in `outbox_events.last_error`.
  Look at the position before you resend anything.
- **Backups:** use point-in-time recovery and practise a restore. Redis holds nothing that must be kept.
- **Watch:** the age of the oldest pending outbox row, `FAILED` events and the readiness check.
- **Rollback:** deploy the previous image. Downgrade the schema only if the migration requires it.
