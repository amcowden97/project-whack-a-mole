from datetime import datetime, timedelta, timezone

import pytest

from whackamole.domain import ConsentEventType, ConsentStatus, MessagingPreferences
from whackamole.messaging import (
    CoachService, ComplianceService, ComplianceTemplates, ConsentRequiredError,
    NotificationScheduler, RecordingSMSProvider,
)


PHONE = "+15551234567"
NOW = datetime(2026, 8, 16, 12, tzinfo=timezone.utc)


@pytest.fixture
def compliance(repository):
    provider = RecordingSMSProvider()
    templates = ComplianceTemplates(
        "Project Whack-a-Mole", "Up to 2 messages/day; frequency varies.",
        "support@whackamole.test", "https://whackamole.test/privacy.html",
        "https://whackamole.test/terms.html", "test-v1",
    )
    coach = CoachService(repository, provider)
    return ComplianceService(repository, provider, templates, coach), provider, templates


def test_start_and_yes_create_auditable_double_opt_in(repository, compliance) -> None:
    service, provider, _ = compliance
    start = service.process_inbound(PHONE, "START", NOW, "SM1", "203.0.113.8", "TwilioProxy/1")
    assert repository.consent_summary(PHONE).status is ConsentStatus.PENDING
    assert "Reply YES" in start.body
    assert "Msg & data rates may apply" in start.body
    assert "https://whackamole.test/privacy.html" in start.body
    confirmed = service.process_inbound(PHONE, "YES", NOW + timedelta(minutes=1), "SM2", "203.0.113.8", "TwilioProxy/1")
    summary = repository.consent_summary(PHONE)
    assert summary.status is ConsentStatus.ACTIVE
    assert summary.opt_in_requested_at == NOW
    assert summary.confirmed_at == NOW + timedelta(minutes=1)
    assert summary.method == "sms_keyword"
    events = repository.list_consent_events(PHONE)
    assert [event.event_type for event in events] == [ConsentEventType.OPT_IN_REQUESTED, ConsentEventType.CONSENT_CONFIRMED]
    assert events[0].source_ip == "203.0.113.8"
    assert events[0].user_agent == "TwilioProxy/1"
    assert events[0].disclosure_version == "test-v1"
    assert "You're enrolled" in confirmed.body
    assert len(provider.sent) == 2


def test_yes_without_start_does_not_enroll(repository, compliance) -> None:
    service, _, _ = compliance
    reply = service.process_inbound(PHONE, "YES", NOW)
    assert repository.consent_summary(PHONE).status is ConsentStatus.NONE
    assert "Reply YES to confirm" in reply.body


def test_help_is_available_without_enrolling(repository, compliance) -> None:
    service, _, _ = compliance
    reply = service.process_inbound(PHONE, "HELP", NOW)
    assert "support@whackamole.test" in reply.body
    assert "Reply STOP" in reply.body
    assert repository.consent_summary(PHONE).status is ConsentStatus.NONE


def test_stop_immediately_blocks_coaching_and_scheduling(repository, compliance) -> None:
    service, provider, _ = compliance
    service.process_inbound(PHONE, "START", NOW)
    service.process_inbound(PHONE, "YES", NOW + timedelta(minutes=1))
    stopped = service.process_inbound(PHONE, "UNSUBSCRIBE", NOW + timedelta(minutes=2))
    assert "unsubscribed" in stopped.body
    assert repository.consent_summary(PHONE).status is ConsentStatus.OPTED_OUT
    coach = CoachService(repository, provider)
    with pytest.raises(ConsentRequiredError):
        coach.send_evening(PHONE, NOW + timedelta(hours=1))
    repository.save_preferences(MessagingPreferences(PHONE))
    assert NotificationScheduler(repository, coach).run_pending(NOW.replace(hour=8)) == []


@pytest.mark.parametrize("keyword", ["STOP", "STOPALL", "UNSUBSCRIBE", "CANCEL", "END", "QUIT"])
def test_required_opt_out_keywords(repository, compliance, keyword) -> None:
    service, _, _ = compliance
    service.process_inbound(PHONE, "START", NOW)
    service.process_inbound(PHONE, "YES", NOW + timedelta(minutes=1))
    reply = service.process_inbound(PHONE, keyword.lower(), NOW + timedelta(minutes=2))
    assert "unsubscribed" in reply.body
    assert repository.consent_summary(PHONE).status is ConsentStatus.OPTED_OUT


def test_opted_out_user_must_restart_double_opt_in(repository, compliance) -> None:
    service, _, _ = compliance
    service.process_inbound(PHONE, "START", NOW)
    service.process_inbound(PHONE, "YES", NOW + timedelta(minutes=1))
    service.process_inbound(PHONE, "STOP", NOW + timedelta(minutes=2))
    assert service.process_inbound(PHONE, "YES", NOW + timedelta(minutes=3)) is None
    assert repository.consent_summary(PHONE).status is ConsentStatus.OPTED_OUT
    service.process_inbound(PHONE, "START", NOW + timedelta(minutes=4))
    assert repository.consent_summary(PHONE).status is ConsentStatus.PENDING
    service.process_inbound(PHONE, "YES", NOW + timedelta(minutes=5))
    assert repository.consent_summary(PHONE).status is ConsentStatus.ACTIVE
    assert len(repository.list_consent_events(PHONE)) == 5


def test_compliance_templates_render_required_disclosures(compliance) -> None:
    _, _, templates = compliance
    request = templates.opt_in_request()
    for required in ("Project Whack-a-Mole", "Up to 2 messages/day", "Msg & data rates may apply",
                     "Reply YES", "HELP", "STOP", templates.privacy_url, templates.terms_url):
        assert required in request
    help_message = templates.help()
    for required in (templates.support_email, "STOP", templates.privacy_url, templates.terms_url):
        assert required in help_message
    assert len(request) <= 320
    assert len(help_message) <= 320


def test_twilio_advanced_opt_out_event_does_not_send_duplicate(repository, compliance) -> None:
    service, provider, _ = compliance
    assert service.process_inbound(PHONE, "START", NOW, response_already_sent=True) is None
    assert repository.consent_summary(PHONE).status is ConsentStatus.PENDING
    assert provider.sent == []
    service.process_inbound(PHONE, "YES", NOW + timedelta(minutes=1))
    assert service.process_inbound(PHONE, "STOP", NOW + timedelta(minutes=2), response_already_sent=True) is None
    assert repository.consent_summary(PHONE).status is ConsentStatus.OPTED_OUT
    assert len(provider.sent) == 1
