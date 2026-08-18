import argparse
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from scripts.backup import verify_database


def restore(backup_path: Path, database_path: Path, confirmation: bool) -> Path | None:
    if not confirmation:
        raise ValueError("Restore requires --confirm after API and scheduler services are stopped")
    if backup_path.resolve() == database_path.resolve():
        raise ValueError("Backup and destination paths must be different")
    verify_database(backup_path)
    database_path.parent.mkdir(parents=True, exist_ok=True)
    safety_backup: Path | None = None
    if database_path.exists():
        safety_backup = database_path.with_name(
            f"{database_path.stem}.before-restore-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.db"
        )
        current = sqlite3.connect(database_path, timeout=30)
        safety = sqlite3.connect(safety_backup)
        try:
            current.backup(safety)
        finally:
            safety.close()
            current.close()
        verify_database(safety_backup)
    temporary = database_path.with_suffix(".restore-incomplete")
    if temporary.exists():
        temporary.unlink()
    source = sqlite3.connect(f"file:{backup_path.as_posix()}?mode=ro", uri=True)
    destination = sqlite3.connect(temporary)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()
    verify_database(temporary)
    for suffix in ("-wal", "-shm"):
        sidecar = Path(f"{database_path}{suffix}")
        if sidecar.exists():
            sidecar.unlink()
    temporary.replace(database_path)
    verify_database(database_path)
    return safety_backup


def main() -> None:
    parser = argparse.ArgumentParser(description="Restore a verified Project Whack-a-Mole SQLite backup")
    parser.add_argument("backup", type=Path)
    parser.add_argument("database", type=Path)
    parser.add_argument("--confirm", action="store_true")
    arguments = parser.parse_args()
    safety_backup = restore(arguments.backup, arguments.database, arguments.confirm)
    print(f"Restored {arguments.backup} to {arguments.database}")
    if safety_backup:
        print(f"Pre-restore safety backup: {safety_backup}")


if __name__ == "__main__":
    main()
