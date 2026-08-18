import argparse
from datetime import datetime, timezone
from urllib.request import urlopen

from whackamole.config import Settings
from whackamole.repositories import SQLiteRepository


def api_check(url: str) -> bool:
    with urlopen(url, timeout=5) as response:
        return response.status == 200


def scheduler_check(settings: Settings) -> bool:
    repository = SQLiteRepository(settings.database_path)
    heartbeat = repository.get_heartbeat("scheduler")
    if heartbeat is None or heartbeat.status not in {"running", "degraded"}:
        return False
    return (datetime.now(timezone.utc) - heartbeat.heartbeat_at).total_seconds() <= settings.scheduler_stale_seconds


def main() -> None:
    parser = argparse.ArgumentParser(description="Project Whack-a-Mole container health check")
    parser.add_argument("service", choices=("api", "scheduler"))
    parser.add_argument("--url", default="http://127.0.0.1:8000/health/ready")
    arguments = parser.parse_args()
    try:
        healthy = api_check(arguments.url) if arguments.service == "api" else scheduler_check(Settings.from_environment())
    except Exception:
        healthy = False
    raise SystemExit(0 if healthy else 1)


if __name__ == "__main__":
    main()
