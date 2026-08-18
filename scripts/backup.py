import argparse
import logging
import signal
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from whackamole.config import Settings, configure_logging


logger = logging.getLogger(__name__)


def verify_database(path: Path) -> None:
    connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        result = connection.execute("PRAGMA integrity_check").fetchone()[0]
        if result != "ok":
            raise RuntimeError(f"SQLite integrity check failed: {result}")
    finally:
        connection.close()


def create_backup(database_path: Path, backup_directory: Path, now: datetime | None = None) -> Path:
    now = now or datetime.now(timezone.utc)
    if not database_path.exists():
        raise FileNotFoundError(f"Database does not exist: {database_path}")
    backup_directory.mkdir(parents=True, exist_ok=True)
    destination = backup_directory / f"whackamole-{now.strftime('%Y%m%dT%H%M%S%fZ')}.db"
    temporary = destination.with_suffix(".db.incomplete")
    if temporary.exists():
        temporary.unlink()
    source = sqlite3.connect(database_path, timeout=30)
    target = sqlite3.connect(temporary)
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()
    verify_database(temporary)
    temporary.replace(destination)
    logger.info("backup_created", extra={
        "event": "backup.created", "path": str(destination), "size_bytes": destination.stat().st_size,
    })
    return destination


def prune_backups(backup_directory: Path, retention_days: int, now: datetime | None = None) -> list[Path]:
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=retention_days)
    removed: list[Path] = []
    for path in backup_directory.glob("whackamole-*.db"):
        modified = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
        if modified < cutoff:
            path.unlink()
            removed.append(path)
    if removed:
        logger.info("backups_pruned", extra={"event": "backup.pruned", "count": len(removed)})
    return removed


def main() -> None:
    parser = argparse.ArgumentParser(description="Create verified online SQLite backups")
    parser.add_argument("--once", action="store_true", help="Create one backup and exit")
    parser.add_argument("--verify", type=Path, help="Verify an existing backup and exit")
    arguments = parser.parse_args()
    settings = Settings.from_environment()
    settings.validate("backup")
    configure_logging(settings, "backup")
    if arguments.verify:
        verify_database(arguments.verify)
        logger.info("backup_verified", extra={"event": "backup.verified", "path": str(arguments.verify)})
        return
    database_path = Path(settings.database_path)
    backup_directory = Path(settings.backup_directory)
    stopping = threading.Event()

    def stop(_signum: int, _frame: object) -> None:
        stopping.set()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    logger.info("backup_worker_started", extra={"event": "service.start", "service": "backup"})
    try:
        while not stopping.is_set():
            try:
                create_backup(database_path, backup_directory)
                prune_backups(backup_directory, settings.backup_retention_days)
            except Exception:
                logger.exception("backup_cycle_failed", extra={"event": "backup.error"})
                if arguments.once:
                    raise
            if arguments.once or stopping.wait(settings.backup_interval_hours * 3600):
                break
    finally:
        logger.info("backup_worker_stopped", extra={"event": "service.stop", "service": "backup"})


if __name__ == "__main__":
    main()
