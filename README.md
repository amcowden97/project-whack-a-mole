# Project Whack-a-Mole

Core backend for measuring home-maintenance health and recommending the most valuable recovery actions.

## Run locally

Requires Python 3.11 or newer.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
pip install -e ".[dev]"
uvicorn whackamole.api.app:app --reload
```

The SQLite database defaults to `whackamole.db`. Set `WHACKAMOLE_DATABASE` to use another path. Interactive API documentation is available at `http://127.0.0.1:8000/docs`, and the OpenAPI document at `/openapi.json`.

## API

| Method | Path | Purpose |
|---|---|---|
| `GET`, `POST` | `/areas` | List or create areas |
| `GET`, `POST` | `/maintenance-items` | List or create maintenance items |
| `POST` | `/maintenance-items/{id}/completions` | Record a completion |
| `GET` | `/health` | Consolidated operational status plus current home, area, and item health |
| `GET` | `/health/live` | API process liveness |
| `GET` | `/health/ready` | API and SQLite readiness |
| `GET` | `/ready` | Short readiness alias for deployment probes |
| `GET` | `/health/scheduler` | Persisted scheduler heartbeat status |
| `GET` | `/areas/{id}/health` | Health for one area |
| `GET` | `/recovery-recommendations` | Actions ranked by home-health gain per minute |
| `GET` | `/coach/daily-briefing` | Grounded personalized daily coaching summary |
| `GET` | `/coach/weekly-report` | Seven-day health and recovery report |
| `GET` | `/coach/profile` | Transparent habits inferred from completion history |
| `GET` | `/coach/forecast` | Explainable area decline forecasts from decay models |
| `POST` | `/coach/understand-completion` | Interpret conversational completion language |
| `GET`, `PUT` | `/messaging/preferences/{phone}` | Read or configure SMS preferences |
| `GET` | `/messaging/history/{phone}` | Review inbound and outbound messages |
| `GET` | `/messaging/consent/{phone}` | Review derived consent state and immutable audit events |
| `POST` | `/sms/webhook` | Receive a signed Twilio SMS webhook |
| `POST` | `/sms/status` | Receive Twilio delivery-status updates |
| `POST` | `/messaging/{phone}/morning` | Send a morning summary on demand |
| `POST` | `/messaging/{phone}/evening` | Send an evening check-in on demand |
| `POST` | `/messaging/run-scheduled` | Run due notification jobs once |

Health endpoints accept an optional timezone-aware `at` query parameter, which makes calculations reproducible. Recommendations accept an optional positive `limit`.

### Example

```bash
curl -X POST http://localhost:8000/areas -H "Content-Type: application/json" \
  -d '{"identifier":"kitchen","display_name":"Kitchen","weight":1}'

curl -X POST http://localhost:8000/maintenance-items -H "Content-Type: application/json" \
  -d '{"identifier":"sink","area_id":"kitchen","display_name":"Clean sink","decay_model":"linear","expected_interval_hours":168,"weight":1,"estimated_completion_minutes":10}'

curl -X POST http://localhost:8000/maintenance-items/sink/completions -H "Content-Type: application/json" -d '{}'
curl http://localhost:8000/health
curl http://localhost:8000/recovery-recommendations
```

## Health rules

- An item without a completion has 0% health.
- Linear decay falls from 100% to 0% over the expected interval.
- Fixed-schedule decay remains at 100% until the interval ends, then becomes 0%.
- Item weights determine area health; area weights determine overall home health.
- Empty areas and an empty home are treated as 100% healthy because no maintenance is due.
- Recovery actions estimate the immediate overall-home improvement if an item is restored to 100%, then rank by improvement per minute.

## Test

```bash
pytest
```

## Container deployment

```bash
cp .env.example .env
# Replace every example value, then:
docker compose config --quiet
docker compose build --pull
docker compose up -d
```

The production stack includes API, scheduler, verified backup worker, Caddy HTTPS/static hosting, persistent named volumes, health checks, automatic restarts, and bounded container logs. Follow the complete [operator guide](OPERATIONS.md) for installation, Twilio webhooks, monitoring, upgrades, backup/restore, native systemd deployment, and troubleshooting.

See the exhaustive [configuration reference](docs/CONFIGURATION.md) and record live acceptance evidence in the [Production Deployment v1 verification record](docs/PRODUCTION_VERIFICATION.md).

The repository layer is expressed as a protocol and the business services depend only on it, so SQLite can be replaced without changing decay, health, recovery, or API rules.

## AI coaching layer

`CoachingService` consumes the existing health snapshots, recovery planner, completion
history, message preferences, and conversation context. It never recalculates recovery
impact in a prompt. Structured recommendations contain catalog IDs and measured impact,
and unknown IDs are rejected by the grounding boundary.

AI wording is provider-neutral through the `AIProvider` protocol. `ChainedProvider` can
try local and cloud adapters in order, then falls back to deterministic rules whenever
a provider is unavailable or returns invalid output. Versioned prompt contracts live in
`src/whackamole/coaching/prompts/`; adding future calendar, weather, or occupancy facts
uses `CoachingContext.extensions` without changing the service interface.

## SMS coach configuration

Twilio configuration is read only from environment variables; credentials are never stored in source or SQLite.

| Variable | Purpose |
|---|---|
| `TWILIO_ACCOUNT_SID` | Twilio account identifier |
| `TWILIO_AUTH_TOKEN` | API credential and webhook-signing secret |
| `TWILIO_FROM_NUMBER` | Sending number in E.164 format |
| `WHACKAMOLE_PUBLIC_BASE_URL` | Public HTTPS origin used for callbacks and signature validation |
| `TWILIO_VALIDATE_SIGNATURES` | Set to `false` only for local webhook development |
| `WHACKAMOLE_DATABASE` | Shared SQLite path for the API and scheduler |
| `SMS_BRAND_NAME` | Sender identity shown in every message |
| `SMS_MESSAGE_FREQUENCY` | Frequency disclosure used in enrollment, confirmation, and HELP |
| `SMS_SUPPORT_EMAIL` | Real monitored support contact |
| `SMS_PRIVACY_URL` | Public HTTPS Privacy Policy URL |
| `SMS_TERMS_URL` | Public HTTPS Terms & Conditions URL |
| `SMS_DISCLOSURE_VERSION` | Version stored with each consent event for audit evidence |

Configure the Twilio number's incoming-message webhook as `POST https://your-host/sms/webhook`. When `WHACKAMOLE_PUBLIC_BASE_URL` is configured, outgoing messages also request delivery updates at `/sms/status`.

The API can run locally without Twilio for health and preference management. For local incoming-webhook development, set `TWILIO_VALIDATE_SIGNATURES=false`; sending still requires valid Twilio credentials. Automated tests inject an in-memory provider and never contact Twilio. When live Twilio credentials are present, startup rejects placeholder support or policy URLs to prevent noncompliant production messaging.

## SMS enrollment and consent enforcement

Enrollment is a double opt-in:

1. The user texts `START` and the application records an `opt_in_requested` event.
2. The response identifies Project Whack-a-Mole, describes message content and frequency, discloses possible message/data rates, links both policies, gives HELP/STOP instructions, and asks for `YES`.
3. Only `YES` received while consent is pending records `consent_confirmed` and enables coaching.

`STOP`, `STOPALL`, `UNSUBSCRIBE`, `CANCEL`, `END`, `QUIT`, `OPTOUT`, and `REVOKE` immediately record an opt-out. Scheduled sends, manual coaching endpoints, and conversational confirmations all enforce active consent at the service boundary. An opted-out number must text START and then YES again. HELP remains available without enrollment.

Consent events are append-only and retain the phone number, event timestamp, consent method, disclosure version, source IP, and user agent when available. Conversation history separately records inbound/outbound bodies and provider delivery status.

### Twilio Messaging Service setup

1. Add the 10DLC number to a Twilio Messaging Service and configure `POST https://your-api.example/sms/webhook` as its incoming-message webhook.
2. Enable Advanced Opt-Out in the Twilio Console. Configure the exact opt-out keywords above; configure `START, UNSTOP` for opt-in and `HELP` for help. **Do not configure YES as a Twilio opt-in keyword** because this application uses YES as its second confirmation step.
3. Copy the generated enrollment, opt-out, and HELP wording from [the campaign worksheet](docs/campaign-submission.md) into Twilio's Advanced Opt-Out responses. Twilio sends those keyword replies itself and includes `OptOutType` in the signed webhook. The application records the event and suppresses a duplicate reply when that field is present.
4. Keep signature validation enabled in production and set `WHACKAMOLE_PUBLIC_BASE_URL` to the exact externally visible HTTPS origin. A proxy URL mismatch causes valid signatures to fail.
5. Test START, YES, HELP, every opt-out synonym, re-enrollment, and a scheduled message from a real handset before campaign submission.

Twilio's default and Advanced Opt-Out layers can block an application-originated message after STOP. Keeping Twilio's keyword configuration, campaign registration, deployed disclosure, and application templates identical avoids double replies and inconsistent audit state.

## Public compliance site

The static site lives in `docs/` and requires no server-side code:

[SMS enrollment](https://amcowden97.github.io/project-whack-a-mole/) · [Privacy Policy](https://amcowden97.github.io/project-whack-a-mole/privacy.html) · [SMS Terms & Conditions](https://amcowden97.github.io/project-whack-a-mole/terms.html)

- `docs/index.html` — public SMS purpose and double-opt-in instructions
- `docs/privacy.html` — Privacy Policy and mobile-information non-sharing disclosure
- `docs/terms.html` — SMS Terms & Conditions
- `docs/campaign-submission.md` — ready-to-copy campaign fields, samples, and checklist
- `docs/PUBLICATION_CHECKLIST.md` — publication gate, live URL evidence, and Twilio resubmission record
- `campaign-assets/opt-in-page.png` — browser-rendered enrollment screenshot

The Twilio number, monitored support email, and GitHub Pages origin are configured in `docs/site-config.js` and mirrored in `.env.example`. Before production SMS delivery, the operator must still provide private Twilio credentials in an uncommitted `.env` and confirm the registered legal brand in Twilio.

Run the fail-closed publication check before pushing and again against the live site:

```bash
python scripts/verify_campaign.py --env-file .env.example
python scripts/verify_campaign.py --env-file .env.example \
  --live-base-url https://amcowden97.github.io/project-whack-a-mole/
```

The command rejects placeholder campaign values, missing disclosures, source/environment mismatches, non-HTTPS deployment URLs, and non-200 live pages. The repository must not be presented as campaign-ready until it passes.

### GitHub Pages deployment

1. Push the repository to GitHub after replacing the placeholders.
2. Open **Settings → Pages** for the repository.
3. Choose **Deploy from a branch**, select the production branch, and choose the `/docs` folder.
4. Wait for the HTTPS site, then open the enrollment, Privacy, and Terms URLs without authentication and test every link on mobile and desktop.
5. Put those exact URLs in `SMS_PRIVACY_URL`, `SMS_TERMS_URL`, and the Twilio campaign form. Capture a fresh screenshot from the deployed page for final evidence.

Use the worksheet checklist before submission. A2P approval also requires a paid Twilio account, approved customer profile/brand, a US 10DLC number, a Messaging Service, accurate business identity, and manual vetting. This implementation assists compliance but is not legal advice and cannot guarantee carrier or regulatory approval.

### Scheduled messages

Run the provider-neutral scheduler as a second process sharing the same database:

```bash
python -m whackamole.run_scheduler
```

It polls once per minute. Morning and evening times are interpreted in each contact's IANA time zone, quiet hours are enforced, and a persisted history check prevents duplicate sends on the same local date. The `/messaging/run-scheduled` endpoint is also available for an external cron or platform scheduler.
## User intelligence

The service keeps a single-household user model in the local SQLite database. Profile settings,
anonymized behavior signals, recommendation feedback, pending inferred preferences, and encouraging
habit insights are available under `/user/*` and `/recommendations/{item_id}/feedback`. Inferences
need explicit confirmation through `PUT /user/inferences/{id}` before recovery planning uses them.

`GET /user/data-export` returns all user-model data and `DELETE /user/data` permanently removes it.
The service contains no user-intelligence cloud sync, external analytics, or automatic sharing.
