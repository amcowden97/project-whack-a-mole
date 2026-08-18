# Production configuration reference

Project Whack-a-Mole reads configuration from environment variables. Docker Compose loads the file selected by `WHACKAMOLE_ENV_FILE` (default `.env`). Copy `.env.example` to `.env`, restrict it to the operator, and never commit the populated file.

Production startup fails before serving traffic if required settings are missing or invalid.

## Application and storage

| Variable | Required in production | Default | Description |
|---|---:|---|---|
| `WHACKAMOLE_ENV` | Yes | `development` | `development`, `test`, or `production`. Production enables strict validation. |
| `WHACKAMOLE_DATABASE` | Yes | `whackamole.db` | SQLite path. Compose forces `/data/whackamole.db` on a persistent volume. |
| `WHACKAMOLE_PUBLIC_BASE_URL` | Yes | unset | Exact public HTTPS origin, with no path/query/fragment, used for Twilio signatures and callbacks. |
| `WHACKAMOLE_TIMEZONE` | Yes | `UTC` | Valid IANA time zone used for newly created messaging preferences. |
| `WHACKAMOLE_IMAGE_TAG` | No | `latest` | Compose image tag, useful for explicit releases and rollback. |
| `WHACKAMOLE_ENV_FILE` | No | `.env` | Alternate Compose service environment file; mainly used by isolated smoke tests. |

## Twilio and compliance

| Variable | Required in production | Default | Description |
|---|---:|---|---|
| `TWILIO_ACCOUNT_SID` | Yes | unset | 34-character `AC…` account SID. |
| `TWILIO_AUTH_TOKEN` | Yes | unset | Twilio API credential and incoming-webhook signing secret. Treated as sensitive. |
| `TWILIO_FROM_NUMBER` | Yes | unset | Campaign number in E.164 form, such as `+15551234567`. |
| `TWILIO_VALIDATE_SIGNATURES` | Yes (`true`) | `true` | Reject unsigned/invalid Twilio webhooks. Production refuses `false`. |
| `SMS_BRAND_NAME` | Yes | `Project Whack-a-Mole` | Sender identity included in SMS copy. It must align with the registered brand. |
| `SMS_MESSAGE_FREQUENCY` | Yes | `Up to 2 messages/day; frequency varies.` | Disclosure rendered in enrollment, confirmation, and HELP messages. |
| `SMS_SUPPORT_EMAIL` | Yes | placeholder | Real, monitored support contact. Example-domain values are rejected. |
| `SMS_PRIVACY_URL` | Yes | placeholder | Public HTTPS Privacy Policy page. Example-domain and HTTP values are rejected. |
| `SMS_TERMS_URL` | Yes | placeholder | Public HTTPS Terms page. Example-domain and HTTP values are rejected. |
| `SMS_DISCLOSURE_VERSION` | Yes | `2026-08-16` | Version stored on every append-only consent event. Increment whenever enrollment disclosures materially change. |

## Default coaching schedule

These defaults are copied when a phone first starts enrollment. Updating deployment defaults does not silently overwrite an existing user's saved preferences.

| Variable | Required | Default | Description |
|---|---:|---|---|
| `DEFAULT_MORNING_TIME` | No | `08:00` | Local morning send time (`HH:MM` or `HH:MM:SS`). |
| `DEFAULT_EVENING_TIME` | No | `19:00` | Local evening send time. Evening messages remain disabled until enabled in preferences. |
| `DEFAULT_QUIET_HOURS_START` | No | unset | Local quiet-hours start. Must be supplied with the end value. |
| `DEFAULT_QUIET_HOURS_END` | No | unset | Local quiet-hours end. Overnight ranges are supported. |
| `DEFAULT_DAILY_MINUTES` | No | `15` | Recovery-planning time budget, from 1 through 240 minutes. |
| `SCHEDULER_POLL_SECONDS` | No | `60` | Interruptible polling interval. |
| `SCHEDULER_STALE_SECONDS` | No | `180` | Heartbeat age considered stale; must exceed the polling interval. |

## Logging

| Variable | Required | Default | Description |
|---|---:|---|---|
| `LOG_LEVEL` | No | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL`. Health calculation events require `DEBUG`. |
| `LOG_FORMAT` | No | `json` | `json` for monitoring systems or `text` for local reading. |
| `LOG_FILE` | No | unset | Optional native-installation log file. Leave unset in containers so stdout is captured. |
| `LOG_MAX_BYTES` | No | `10485760` | Native rotating-file size threshold. |
| `LOG_BACKUP_COUNT` | No | `5` | Number of rotated native files retained. |
| `DOCKER_LOG_MAX_SIZE` | No | `10m` | Per-file Docker `json-file` rotation threshold. |
| `DOCKER_LOG_MAX_FILES` | No | `5` | Rotated Docker files retained per service. |

Structured events include service lifecycle, scheduler cycles/sends/errors, inbound and outbound SMS, parsing failures, compliance commands, backup execution, readiness errors, and unexpected exceptions. Phone numbers are masked and inbound message bodies are not logged.

## Backup

| Variable | Required | Default | Description |
|---|---:|---|---|
| `BACKUP_DIRECTORY` | Yes for backup worker | `backups` | Destination directory. Compose forces `/backups` on its own persistent volume. |
| `BACKUP_INTERVAL_HOURS` | No | `24` | Hours between verified online backups. The worker also backs up immediately after startup. |
| `BACKUP_RETENTION_DAYS` | No | `30` | Age after which scheduled backup files are pruned. |

## HTTPS edge

| Variable | Required for Compose | Default | Description |
|---|---:|---|---|
| `PUBLIC_DOMAIN` | Yes | placeholder | Public DNS hostname Caddy serves. Do not include a scheme or path. |
| `ACME_EMAIL` | Yes | placeholder | Contact for automatic certificate issuance and expiry notices. |

Caddy needs inbound TCP 80/443 and UDP 443. Caddy certificate state is stored in persistent `caddy_data` and `caddy_config` volumes.

## Validation commands

```bash
docker compose config --quiet
docker compose run --rm --no-deps api python -c "from whackamole.config import Settings; Settings.from_environment().validate('api'); print('configuration valid')"
```

The second command intentionally fails with a targeted error when a value is unusable. Avoid printing the environment or `.env` contents because they contain the Twilio auth token.

