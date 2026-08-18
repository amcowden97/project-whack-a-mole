# Production Deployment v1 verification record

This document separates locally verified implementation evidence from checks that require the approved Twilio campaign, public DNS, a Docker host, a real handset, and elapsed time. Do not mark an external check complete without recording evidence.

## Automated implementation evidence

| Check | Result | Evidence |
|---|---|---|
| Complete Python regression suite | Passed locally | `pytest -q` |
| Clean application/database start | Passed locally | `test_clean_start_health_and_lifecycle` |
| Environment rejection and valid production configuration | Passed locally | `test_production_configuration_fails_clearly` |
| Database persistence after repository reopen | Passed locally | `test_database_persists_when_repository_reopens` |
| Scheduler fresh/stale heartbeat reporting | Passed locally | `test_scheduler_health_reports_fresh_and_stale` |
| Online backup integrity, guarded restore, safety copy | Passed locally | `test_verified_backup_restore_and_safety_copy` |
| Backup retention | Passed locally | `test_backup_retention` |
| Compose file structure | Passed locally | YAML parse/assertion command in handoff |
| Real container lifecycle | Pending Docker host | `sh scripts/smoke-compose.sh` |
| Live Twilio workflow | Pending approved campaign and handset | Procedure below |
| Continuous 24-hour run | Pending deployed host and elapsed run | Soak procedure below |

## A. Docker-host verification

Run this before connecting the production Twilio number:

```bash
sh scripts/smoke-compose.sh | tee compose-smoke.log
```

The isolated smoke project verifies a fresh build, API/scheduler startup, forced SIGKILL recovery, explicit container recreation, database persistence, scheduler resumption, backup creation, containerized restore, and post-restore health. Attach `compose-smoke.log` and record:

- Date/time (UTC):
- Host/OS:
- Docker Engine version:
- Docker Compose version:
- Git revision/image tag:
- Result:
- Notes:

## B. Production preflight

```bash
docker compose config --quiet
docker compose up -d
docker compose ps
curl --fail https://REPLACE_DOMAIN/health
curl --fail https://REPLACE_DOMAIN/ready
docker compose logs --since=10m api scheduler backup caddy
```

Confirm `/health` includes `status`, `api`, `database`, `scheduler`, `version`, and a UTC `timestamp`. Do not proceed unless database is `ok`, scheduler is `running`, `/ready` is HTTP 200, and logs contain no `ERROR` or `CRITICAL` events.

Record deployed values without secrets:

- Verification date/time (UTC):
- Public origin:
- Git revision/image tag:
- A2P campaign SID (redacted if needed):
- Twilio number (last four digits only):
- Operator:

## C. Live Twilio workflow

Use a handset included in the intended personal-use deployment. Save redacted screenshots and query `/messaging/consent/{phone}` and `/messaging/history/{phone}` through the container-local API when evidence is requested. Never put the Twilio auth token in evidence.

| Step | Action | Expected result | Actual time/result |
|---:|---|---|---|
| 1 | Send `START` | One disclosure response; consent becomes `pending`; request event includes timestamp/method/disclosure version. | |
| 2 | Send `YES` | Enrollment confirmation; consent becomes `active`. | |
| 3 | Send `HELP` | Brand, support, frequency, STOP, Privacy, and Terms information; enrollment remains active. | |
| 4 | Trigger morning summary at the configured local time | One branded, concise, health-driven message with opt-out reminder. | |
| 5 | Enable and trigger evening check-in | One encouraging check-in with opt-out reminder. | |
| 6 | Reply naturally with a configured task, such as `Did the dishes` | Completion recorded; encouraging area/home-health confirmation returned. | |
| 7 | Inspect message history after Twilio processes callbacks | Outbound provider SID reaches `delivered`, `undelivered`, or another final Twilio status. | |
| 8 | Send `STOP` | One final opt-out confirmation; consent becomes `opted_out`; later scheduled/manual coaching is blocked. | |
| 9 | Wait through the next due schedule or invoke a controlled send | No coaching SMS is delivered while opted out. | |
| 10 | Send `START`, then `YES` | Full double opt-in repeats and consent returns to active. | |

Container-local audit examples (URL-encode the leading `+` as `%2B`):

```bash
docker compose exec api python -c "import json,urllib.request; print(json.load(urllib.request.urlopen('http://127.0.0.1:8000/messaging/consent/%2BREPLACE_NUMBER')))"
docker compose exec api python -c "import json,urllib.request; print(json.load(urllib.request.urlopen('http://127.0.0.1:8000/messaging/history/%2BREPLACE_NUMBER')))"
```

## D. Persistence, backup, and recovery on production volumes

```bash
docker compose exec backup python /app/scripts/backup.py --once
docker compose exec backup ls -lh /backups
docker compose up -d --force-recreate api scheduler
curl --fail https://REPLACE_DOMAIN/health
```

Confirm consent, preferences, messages, areas, and completions still exist. Schedule a maintenance window and perform the restore drill from `OPERATIONS.md`; verify `/ready`, core data, and a fresh post-restore backup. Record backup filename, integrity result, safety-copy filename, recovery time, and any data loss interval.

## E. Continuous 24-hour run

From a stable machine with HTTPS access to production:

```bash
python scripts/soak.py https://REPLACE_DOMAIN --duration-hours 24 --output soak-results.jsonl
docker compose logs --since=24h api scheduler backup caddy > production-24h.log
```

Acceptance criteria:

- Soak monitor exits zero with no failed sample.
- Scheduler heartbeat remains fresh.
- At least one expected daily backup is verified.
- Expected morning/evening messages arrive once, at configured local times.
- `production-24h.log` contains no `CRITICAL` events and no unexplained `ERROR` events.
- No manual process restart or intervention occurred.

Record:

- Start/end UTC:
- Soak sample count/failures:
- Morning SMS time/provider status:
- Evening SMS time/provider status:
- Backup filename/verification:
- Error review:
- Manual interventions (must be none for acceptance):
- Final result and operator sign-off:

Until sections A–E have recorded passing results, describe the system as deployment-ready—not production-verified for a continuous 24-hour run.

