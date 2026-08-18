from datetime import datetime, time, timezone

from whackamole.domain import ConsentEvent, ConsentEventType, MessagingPreferences
from whackamole.messaging import CoachService, NotificationScheduler, RecordingSMSProvider


def activate(repository, phone, now) -> None:
    repository.add_consent_event(ConsentEvent(phone, ConsentEventType.OPT_IN_REQUESTED, now, "sms_keyword", "test"))
    repository.add_consent_event(ConsentEvent(phone, ConsentEventType.CONSENT_CONFIRMED, now, "sms_keyword", "test"))


def test_scheduler_respects_preferences_and_deduplicates(repository) -> None:
    phone = "+15551234567"
    preferences = MessagingPreferences(
        phone, morning_enabled=True, evening_enabled=True, morning_time=time(8),
        evening_time=time(19), timezone="America/Los_Angeles",
    )
    repository.save_preferences(preferences)
    provider = RecordingSMSProvider()
    scheduler = NotificationScheduler(repository, CoachService(repository, provider))
    now = datetime(2026, 1, 1, 16, 2, tzinfo=timezone.utc)
    activate(repository, phone, now)
    assert scheduler.run_pending(now) == [f"{phone}:morning"]
    assert scheduler.run_pending(now) == []
    assert len(provider.sent) == 1


def test_scheduler_observes_quiet_hours(repository) -> None:
    phone = "+15550000000"
    repository.save_preferences(MessagingPreferences(
        phone, morning_time=time(8), timezone="UTC", quiet_hours_start=time(22), quiet_hours_end=time(9),
    ))
    activate(repository, phone, datetime(2026, 1, 1, 7, tzinfo=timezone.utc))
    provider = RecordingSMSProvider()
    scheduler = NotificationScheduler(repository, CoachService(repository, provider))
    assert scheduler.run_pending(datetime(2026, 1, 1, 8, tzinfo=timezone.utc)) == []
