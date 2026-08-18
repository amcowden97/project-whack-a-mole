from datetime import datetime, timedelta, timezone

from whackamole.domain import Area, ConsentEvent, ConsentEventType, DecayModel, MaintenanceItem, MessageDirection
from whackamole.messaging import CoachService, RecordingSMSProvider


NOW = datetime(2026, 1, 1, 8, tzinfo=timezone.utc)
PHONE = "+15551234567"


def seed(repository) -> None:
    repository.add_area(Area("kitchen", "Kitchen"))
    repository.add_item(MaintenanceItem("dishwasher", "kitchen", "Run dishwasher", DecayModel.LINEAR, timedelta(days=1), 1, 2))
    repository.add_item(MaintenanceItem("sink", "kitchen", "Clean sink", DecayModel.LINEAR, timedelta(days=1), 1, 20))
    repository.add_consent_event(ConsentEvent(PHONE, ConsentEventType.OPT_IN_REQUESTED, NOW - timedelta(minutes=2), "sms_keyword", "test"))
    repository.add_consent_event(ConsentEvent(PHONE, ConsentEventType.CONSENT_CONFIRMED, NOW - timedelta(minutes=1), "sms_keyword", "test"))


def test_morning_summary_is_health_driven_and_time_bounded(repository) -> None:
    seed(repository)
    provider = RecordingSMSProvider()
    coach = CoachService(repository, provider)
    message = coach.send_morning(PHONE, NOW, 15)
    assert "Home Health\n0%" in message.body
    assert "Run dishwasher (2 min)" in message.body
    assert "Clean sink" not in message.body
    assert "0% → 50%" in message.body
    assert provider.sent == [(PHONE, message.body)]


def test_inbound_completion_records_history_and_confirmation(repository) -> None:
    seed(repository)
    provider = RecordingSMSProvider()
    reply = CoachService(repository, provider).process_inbound(PHONE, "Did the dishes", NOW, "SM123")
    assert "Kitchen health is now 50%" in reply.body
    assert "0% → 50%" in reply.body
    history = repository.list_messages(PHONE)
    assert len(history) == 2
    assert {message.direction for message in history} == {MessageDirection.INBOUND, MessageDirection.OUTBOUND}
    assert repository.latest_completions(NOW)["dishwasher"].method == "sms"


def test_unknown_and_nothing_are_encouraging(repository) -> None:
    seed(repository)
    provider = RecordingSMSProvider()
    coach = CoachService(repository, provider)
    assert "couldn't match" in coach.process_inbound(PHONE, "Went walking", NOW).body
    assert "No worries" in coach.process_inbound(PHONE, "Nothing today", NOW).body or "Rest counts" in provider.sent[-1][1]
