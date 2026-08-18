#!/usr/bin/env sh
set -eu

project_name="whackamole-smoke-$$"
smoke_dir="$(mktemp -d)"
smoke_env="$smoke_dir/smoke.env"

cleanup() {
  WHACKAMOLE_ENV_FILE="$smoke_env" docker compose --project-name "$project_name" down --volumes --remove-orphans >/dev/null 2>&1 || true
  rm -rf "$smoke_dir"
}
trap cleanup EXIT INT TERM

cat >"$smoke_env" <<'EOF'
WHACKAMOLE_ENV=production
WHACKAMOLE_DATABASE=/data/whackamole.db
WHACKAMOLE_PUBLIC_BASE_URL=https://home.whackamole.test
WHACKAMOLE_TIMEZONE=UTC
TWILIO_ACCOUNT_SID=AC00000000000000000000000000000000
TWILIO_AUTH_TOKEN=00000000000000000000000000000000
TWILIO_FROM_NUMBER=+15551234567
TWILIO_VALIDATE_SIGNATURES=true
SMS_BRAND_NAME=Project Whack-a-Mole
SMS_MESSAGE_FREQUENCY=Up to 2 messages/day; frequency varies.
SMS_SUPPORT_EMAIL=support@whackamole.test
SMS_PRIVACY_URL=https://home.whackamole.test/privacy.html
SMS_TERMS_URL=https://home.whackamole.test/terms.html
SMS_DISCLOSURE_VERSION=smoke-test
DEFAULT_MORNING_TIME=08:00
DEFAULT_EVENING_TIME=19:00
DEFAULT_DAILY_MINUTES=15
SCHEDULER_POLL_SECONDS=5
SCHEDULER_STALE_SECONDS=30
LOG_LEVEL=INFO
LOG_FORMAT=json
BACKUP_DIRECTORY=/backups
BACKUP_INTERVAL_HOURS=24
BACKUP_RETENTION_DAYS=30
PUBLIC_DOMAIN=home.whackamole.test
ACME_EMAIL=ops@whackamole.test
EOF

export WHACKAMOLE_ENV_FILE="$smoke_env"

wait_for_health() {
  service="$1"
  attempts=0
  until docker compose --project-name "$project_name" exec -T "$service" python -m whackamole.healthcheck "$service"; do
    attempts=$((attempts + 1))
    if [ "$attempts" -ge 30 ]; then
      echo "Timed out waiting for $service health" >&2
      docker compose --project-name "$project_name" logs --tail=100 "$service" >&2
      return 1
    fi
    sleep 2
  done
}

docker compose --project-name "$project_name" config --quiet
docker compose --project-name "$project_name" up --detach --build --wait api scheduler backup
docker compose --project-name "$project_name" exec -T api python -c "from whackamole.domain import Area; from whackamole.repositories import SQLiteRepository; r=SQLiteRepository('/data/whackamole.db'); r.add_area(Area('smoke-marker','Smoke marker')) if r.get_area('smoke-marker') is None else None"

# Exercise graceful Docker restart.
docker compose --project-name "$project_name" restart api scheduler
wait_for_health api
wait_for_health scheduler

# Exercise unexpected process death and automatic restart policy.
docker compose --project-name "$project_name" exec -T api python -c "import os; os.kill(1, 9)" || true
docker compose --project-name "$project_name" exec -T scheduler python -c "import os; os.kill(1, 9)" || true
wait_for_health api
wait_for_health scheduler

# Recreate containers and prove the named database volume survives.
docker compose --project-name "$project_name" up --detach --force-recreate --wait api scheduler backup
docker compose --project-name "$project_name" exec -T api python -c "from whackamole.repositories import SQLiteRepository; assert SQLiteRepository('/data/whackamole.db').get_area('smoke-marker') is not None"

# Create a verified backup, make a later change, restore, and prove the later change is absent.
docker compose --project-name "$project_name" exec -T backup python /app/scripts/backup.py --once
docker compose --project-name "$project_name" exec -T backup python -c "from pathlib import Path; assert list(Path('/backups').glob('whackamole-*.db'))"
docker compose --project-name "$project_name" exec -T api python -c "from whackamole.domain import Area; from whackamole.repositories import SQLiteRepository; SQLiteRepository('/data/whackamole.db').add_area(Area('after-backup','After backup'))"
docker compose --project-name "$project_name" stop api scheduler backup
docker compose --project-name "$project_name" --profile tools run --rm --entrypoint python restore -c "from pathlib import Path; from scripts.restore import restore; backups=sorted(Path('/backups').glob('whackamole-*.db')); assert backups; restore(backups[-1], Path('/data/whackamole.db'), True)"
docker compose --project-name "$project_name" up --detach --wait api scheduler backup
docker compose --project-name "$project_name" exec -T api python -c "from whackamole.repositories import SQLiteRepository; r=SQLiteRepository('/data/whackamole.db'); assert r.get_area('smoke-marker') is not None; assert r.get_area('after-backup') is None"

if docker compose --project-name "$project_name" logs api scheduler backup | grep -E '"level":"(ERROR|CRITICAL)"' >/dev/null; then
  echo "Unexpected ERROR or CRITICAL event found in smoke logs" >&2
  docker compose --project-name "$project_name" logs api scheduler backup >&2
  exit 1
fi

echo "Compose smoke test passed: clean start, graceful restart, SIGKILL recovery, recreation persistence, scheduler resume, backup, restore, and log scan."
