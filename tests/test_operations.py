import os
from datetime import datetime, timedelta, time, timezone

import pytest
from fastapi.testclient import TestClient

from scripts.backup import create_backup, prune_backups, verify_database
from scripts.restore import restore
from whackamole.api import create_app
from whackamole.config import Settings
from whackamole.domain import Area, ServiceHeartbeat
from whackamole.repositories import SQLiteRepository


def test_clean_start_health_and_lifecycle(tmp_path) -> None:
    database = tmp_path / "clean" / "whackamole.db"
    database.parent.mkdir()
    repository = SQLiteRepository(database)
    app = create_app(repository, Settings(database_path=str(database), environment="test"))
    with TestClient(app) as client:
        assert client.get("/health/live").json() == {"status": "ok", "service": "api"}
        assert client.get("/health/ready").json()["database"] == "ok"
        assert client.get("/ready").json()["status"] == "ready"
        health = client.get("/health").json()
        assert health["status"] == "degraded"
        assert health["api"] == {"status": "ok"}
        assert health["database"] == {"status": "ok"}
        assert health["scheduler"]["status"] == "not_started"
        assert health["version"] == "0.1.0"
        assert health["timestamp"].endswith("+00:00")
        assert repository.get_heartbeat("api").status == "running"
    assert repository.get_heartbeat("api").status == "stopped"


def test_scheduler_health_reports_fresh_and_stale(repository) -> None:
    now = datetime.now(timezone.utc)
    app = create_app(repository, Settings(environment="test", scheduler_poll_seconds=10, scheduler_stale_seconds=30))
    client = TestClient(app)
    assert client.get("/health/scheduler").status_code == 503
    repository.update_heartbeat(ServiceHeartbeat("scheduler", now, now, "running"))
    assert client.get("/health/scheduler").status_code == 200
    assert client.get("/health").json()["status"] == "healthy"
    repository.update_heartbeat(ServiceHeartbeat("scheduler", now, now - timedelta(minutes=2), "running"))
    assert client.get("/health/scheduler").status_code == 503


def test_production_configuration_fails_clearly() -> None:
    with pytest.raises(ValueError, match="TWILIO_ACCOUNT_SID"):
        Settings(environment="production").validate("api")
    with pytest.raises(ValueError, match="must use HTTPS"):
        Settings(
            environment="production", twilio_account_sid="AC1", twilio_auth_token="secret",
            twilio_from_number="+15551234567", public_base_url="http://home.test",
        ).validate("api")
    with pytest.raises(ValueError, match="QUIET"):
        Settings(default_quiet_hours_start=time(22)).validate("api")
    valid = Settings(
        environment="production", twilio_account_sid="AC" + "a" * 32,
        twilio_auth_token="s" * 32, twilio_from_number="+15551234567",
        public_base_url="https://home.whackamole.test", sms_support_email="support@whackamole.test",
        sms_privacy_url="https://home.whackamole.test/privacy.html",
        sms_terms_url="https://home.whackamole.test/terms.html",
    )
    valid.validate("api")


def test_environment_time_validation(monkeypatch) -> None:
    monkeypatch.setenv("DEFAULT_MORNING_TIME", "not-a-time")
    with pytest.raises(ValueError, match="DEFAULT_MORNING_TIME"):
        Settings.from_environment()


def test_database_persists_when_repository_reopens(tmp_path) -> None:
    path = tmp_path / "whackamole.db"
    first = SQLiteRepository(path)
    first.initialize()
    first.add_area(Area("kitchen", "Kitchen"))
    second = SQLiteRepository(path)
    second.initialize()
    assert second.get_area("kitchen") == Area("kitchen", "Kitchen")


def test_verified_backup_restore_and_safety_copy(tmp_path) -> None:
    database = tmp_path / "data" / "whackamole.db"
    database.parent.mkdir()
    repository = SQLiteRepository(database)
    repository.initialize()
    repository.add_area(Area("kitchen", "Kitchen"))
    backup = create_backup(database, tmp_path / "backups", datetime(2026, 1, 1, tzinfo=timezone.utc))
    verify_database(backup)
    repository.add_area(Area("garage", "Garage"))
    with pytest.raises(ValueError, match="--confirm"):
        restore(backup, database, False)
    safety = restore(backup, database, True)
    assert safety is not None and safety.exists()
    restored = SQLiteRepository(database)
    assert [area.identifier for area in restored.list_areas()] == ["kitchen"]


def test_backup_retention(tmp_path) -> None:
    directory = tmp_path / "backups"
    directory.mkdir()
    old = directory / "whackamole-20200101T000000Z.db"
    recent = directory / "whackamole-20260101T000000Z.db"
    old.touch()
    recent.touch()
    now = datetime(2026, 1, 2, tzinfo=timezone.utc)
    old_timestamp = (now - timedelta(days=31)).timestamp()
    os.utime(old, (old_timestamp, old_timestamp))
    assert prune_backups(directory, 30, now) == [old]
    assert not old.exists() and recent.exists()
