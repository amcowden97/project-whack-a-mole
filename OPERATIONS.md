# Project Whack-a-Mole operator guide

This runbook deploys the API, scheduler, verified backup worker, Caddy HTTPS proxy, and static compliance site as an always-on household service. Commands assume Linux, Docker Engine, and the Docker Compose plugin unless marked as native/systemd instructions.

## 1. Prerequisites

- A small always-on Linux host or VPS with Docker Engine and `docker compose`.
- A public DNS name whose A/AAAA record points to the host.
- Inbound TCP ports 80 and 443 and UDP 443 allowed through the host and router/firewall.
- A paid Twilio account, registered A2P campaign, Messaging Service, and campaign phone number.
- A real monitored support email and deployed Privacy/Terms URLs.

Enable Docker at boot:

```bash
sudo systemctl enable --now docker
docker compose version
```

Do not expose port 8000 publicly in production. Caddy is the only public entry point.

## 2. Configure the deployment

```bash
git clone REPLACE_WITH_REPOSITORY_URL /opt/whackamole
cd /opt/whackamole
cp .env.example .env
chmod 600 .env
```

Edit `.env` and replace every example or `REPLACE_…` value. Important relationships:

- `PUBLIC_DOMAIN` is a hostname only, such as `home.example.net`.
- `WHACKAMOLE_PUBLIC_BASE_URL` is the matching origin, such as `https://home.example.net`.
- `SMS_PRIVACY_URL` and `SMS_TERMS_URL` may point to Caddy's local static pages (`https://home.example.net/privacy.html`) or the GitHub Pages deployment.
- `WHACKAMOLE_TIMEZONE` uses an IANA name such as `America/Los_Angeles`; default send and quiet-hour times are interpreted in that zone for newly enrolled numbers.
- Existing user preferences are not overwritten when deployment defaults change.
- Keep `TWILIO_VALIDATE_SIGNATURES=true` in production.

Every supported setting, default, validation rule, and secret-handling note is listed in [the configuration reference](docs/CONFIGURATION.md).

Also replace `smsNumber` and `supportEmail` in `docs/site-config.js`. The backend deliberately refuses to start in production with missing Twilio fields, HTTP callback URLs, malformed SIDs/numbers, disabled webhook signatures, or example compliance contacts.

Validate interpolation before starting:

```bash
docker compose config --quiet
```

On a Docker-equipped staging host, run the isolated smoke test before first production deployment. It uses uniquely named temporary volumes and synthetic credentials, then removes its own resources:

```bash
sh scripts/smoke-compose.sh
```

## 3. First start

```bash
docker compose build --pull
docker compose up -d
docker compose ps
docker compose logs --tail=100 api scheduler backup caddy
```

Compose waits for API readiness before starting dependent workers. `restart: unless-stopped` brings services back after process failure, Docker restart, or host reboot. Named volumes retain the database, backups, and Caddy certificates independently of containers and images.

Verify from another machine:

```bash
curl --fail https://home.example.net/health/live
curl --fail https://home.example.net/health/ready
curl --fail https://home.example.net/health/scheduler
curl --fail https://home.example.net/privacy.html
```

The scheduler endpoint may return 503 until its first heartbeat. With defaults, wait up to one minute. Expected container status is `healthy` for API and scheduler.

## 4. Twilio webhooks

Configure the Messaging Service incoming webhook as:

```text
POST https://home.example.net/sms/webhook
```

Outgoing messages automatically request delivery callbacks at:

```text
POST https://home.example.net/sms/status
```

Follow the Advanced Opt-Out setup in the root README and campaign worksheet. Send START, YES, HELP, STOP, START, and YES from a real handset. A 403 in API logs usually means `WHACKAMOLE_PUBLIC_BASE_URL` differs from the URL Twilio signed, commonly because of a hostname, scheme, or proxy mismatch.

After campaign approval, execute and sign off the complete morning, evening, natural-language, callback, opt-out, and re-enrollment procedure in [the production verification record](docs/PRODUCTION_VERIFICATION.md).

## 5. GitHub Pages compliance site

Caddy serves `docs/` at the main domain automatically. To deploy the same files on GitHub Pages instead:

1. Push the final number, contact, policy, and terms content.
2. In repository **Settings → Pages**, choose the production branch and `/docs` folder.
3. Wait for HTTPS, then verify `index.html`, `privacy.html`, and `terms.html` without authentication.
4. Update the backend SMS policy URLs and Twilio campaign to those exact public URLs.

## 6. Local webhook development

Run the API with `WHACKAMOLE_ENV=development`, a local database, test Twilio credentials, the real compliance URLs, and signature validation enabled. Then start a temporary tunnel:

```bash
cloudflared tunnel --url http://localhost:8000
```

Set `WHACKAMOLE_PUBLIC_BASE_URL` to the generated HTTPS origin, restart the API, and temporarily point Twilio's webhook there. Quick Tunnels are development-only and their random URL changes; use Caddy or a managed tunnel for production.

## 7. Logs and monitoring

Application logs are one-line JSON on stdout and include lifecycle, scheduler, SMS direction/status, compliance command, warning, and error events. Phone numbers are masked. Health calculations appear only at `LOG_LEVEL=DEBUG`.

```bash
docker compose logs -f --tail=200 api scheduler backup
docker compose logs --since=1h caddy
docker compose ps
```

Docker's `json-file` driver rotates each service log using `DOCKER_LOG_MAX_SIZE` and `DOCKER_LOG_MAX_FILES`. For native deployment, set `LOG_FILE`; the application uses size-based rotation with `LOG_MAX_BYTES` and `LOG_BACKUP_COUNT`. Journald rotation remains controlled by the host.

Monitor these endpoints every few minutes:

- `/health` — consolidated API, database, scheduler, version, UTC timestamp, and home-health response.
- `/health/live` — API process can answer HTTP.
- `/health/ready` or `/ready` — API can query SQLite.
- `/health/scheduler` — scheduler heartbeat is recent.

Do not use `/health/live` alone for restart decisions when database availability matters.

## 8. Backup, verification, and retention

The backup worker runs immediately at startup and then every `BACKUP_INTERVAL_HOURS`. It uses SQLite's online backup API, verifies `PRAGMA integrity_check`, atomically publishes the backup, and removes backups older than `BACKUP_RETENTION_DAYS`. Normal reads and writes continue during backup.

List and manually create backups:

```bash
docker compose exec backup ls -lh /backups
docker compose exec backup python /app/scripts/backup.py --once
docker compose exec backup python /app/scripts/backup.py --verify /backups/REPLACE_WITH_BACKUP.db
```

Named volumes protect data across upgrades but not disk loss. Regularly copy verified backups to a separate encrypted device or remote storage:

```bash
docker compose cp backup:/backups/REPLACE_WITH_BACKUP.db ./off-host-backups/
```

Test a restore after initial installation and periodically thereafter.

## 9. Restore

Restoration is intentionally guarded and must run while database writers are stopped:

```bash
docker compose stop api scheduler backup
docker compose --profile tools run --rm restore /backups/REPLACE_WITH_BACKUP.db /data/whackamole.db --confirm
docker compose up -d
curl --fail https://home.example.net/health/ready
```

The restore tool verifies the selected backup, creates and verifies a timestamped `whackamole.before-restore-….db` safety copy, clears stale WAL sidecars, restores through SQLite, and verifies the result. Keep the safety copy until application data is confirmed.

## 10. Safe updates and rollback

Never run `docker compose down -v`; `-v` deletes named data volumes.

```bash
docker compose exec backup python /app/scripts/backup.py --once
git pull --ff-only
docker compose build --pull
docker compose up -d --remove-orphans
docker compose ps
curl --fail https://home.example.net/health/ready
```

Compose replaces containers without replacing named volumes. To roll back application code, check out the prior known-good revision, rebuild, and run `docker compose up -d`. Restore the database only if an incompatible data migration occurred; current migrations are additive `CREATE TABLE IF NOT EXISTS` operations.

## 11. Native systemd deployment

Docker Compose is the recommended path. For a native Linux installation:

1. Create a `whackamole` system user and `/opt/whackamole`, `/var/lib/whackamole`, `/var/backups/whackamole`, and `/var/log/whackamole` directories owned by it.
2. Create `/opt/whackamole/.venv`, install the package, and put production variables in root-owned mode-600 `/etc/whackamole.env`. Use `/var/lib/whackamole/whackamole.db` and `/var/backups/whackamole` paths.
3. Copy `ops/systemd/*` to `/etc/systemd/system/` and customize paths if needed.
4. Customize `ops/Caddyfile.native`, install Caddy, and place that file at `/etc/caddy/Caddyfile`.
5. Enable everything:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now whackamole-api whackamole-scheduler whackamole-backup.timer caddy
systemctl status whackamole-api whackamole-scheduler whackamole-backup.timer caddy
```

The timer uses `Persistent=true`, so a missed backup runs after the host returns. systemd restarts failed long-running services and sends SIGTERM for graceful shutdown.

## 12. Troubleshooting

- **API repeatedly exits:** run `docker compose logs api`; production validation names the missing or invalid variable.
- **Caddy cannot obtain a certificate:** verify public DNS and inbound ports 80/443; inspect `docker compose logs caddy`.
- **Webhook returns 403:** align the exact public origin and keep proxy forwarding intact; verify the Twilio auth token.
- **Scheduler health is stale:** inspect scheduler exceptions, host clock, `SCHEDULER_POLL_SECONDS`, and database write permissions.
- **No SMS after STOP:** this is expected until the number sends START and completes YES confirmation again.
- **Database locked:** confirm every service uses the same `/data/whackamole.db`, the volume is writable, and no unsupported file-copy backup job is touching SQLite. WAL and a 10-second busy timeout are enabled.
- **Backup worker is unhealthy or empty:** inspect backup logs and `/backups` permissions; run `--once` followed by `--verify`.
- **Disk growth:** inspect Docker logs, backup retention, safety copies, and volume usage with `docker system df -v`. Do not prune volumes blindly.

## 13. Disaster recovery

Keep `.env` in a secure password manager and copy verified backups off-host. The named Docker backup volume alone does not protect against host or disk loss.

On a replacement host:

1. Install Docker, restore the same source revision, and recreate `.env` from the secured copy.
2. Start only enough of the stack to create the named volumes: `docker compose create api backup`.
3. Copy the latest verified off-host backup into the backup volume.
4. Run the guarded restore command from section 9 against `/data/whackamole.db`.
5. Start the full stack, update public DNS if the address changed, and let Caddy obtain/reuse certificates.
6. Verify `/ready`, scheduler heartbeat, consent/history records, a test SMS exchange, and a new off-host backup.

The default recovery-point objective is up to 24 hours because backups run daily; lower `BACKUP_INTERVAL_HOURS` if that loss window is unacceptable. Recovery time depends on host provisioning, DNS, and Twilio reachability. Perform and record a restore drill before relying on the service.

## 14. 24-hour acceptance run

Use the provided monitor after the live Twilio workflow passes:

```bash
python scripts/soak.py https://home.example.net --duration-hours 24 --output soak-results.jsonl
```

Review the same 24-hour window in container logs and verify the scheduled SMS and daily backup. Record results in [the production verification document](docs/PRODUCTION_VERIFICATION.md); a deployment is not continuously verified until this elapsed run finishes without unexplained errors or manual intervention.
