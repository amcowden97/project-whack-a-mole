import logging
from dataclasses import dataclass
from datetime import datetime, timezone

from whackamole.domain import (
    ConsentEvent, ConsentEventType, ConsentStatus, ConversationMessage,
    DeliveryStatus, MessageDirection, MessagingPreferences,
)
from whackamole.messaging.coach import CoachService
from whackamole.messaging.providers import SMSProvider
from whackamole.repositories import Repository
from whackamole.config.logging import masked_phone


logger = logging.getLogger(__name__)


STOP_COMMANDS = {"STOP", "STOPALL", "UNSUBSCRIBE", "CANCEL", "END", "QUIT", "OPTOUT", "REVOKE"}
START_COMMANDS = {"START", "UNSTOP"}


@dataclass(frozen=True, slots=True)
class ComplianceTemplates:
    brand_name: str
    message_frequency: str
    support_email: str
    privacy_url: str
    terms_url: str
    disclosure_version: str = "2026-08-16"

    def opt_in_request(self) -> str:
        return (
            f"{self.brand_name}: Home-maintenance texts. "
            f"{self.message_frequency} Msg & data rates may apply. Reply YES to confirm enrollment, HELP for help, "
            f"or STOP to cancel. Privacy: {self.privacy_url} Terms: {self.terms_url}"
        )

    def confirmation(self) -> str:
        return (
            f"{self.brand_name}: You're enrolled in home-maintenance coaching texts. {self.message_frequency} "
            "Msg & data rates may apply. Reply HELP for help or STOP to unsubscribe."
        )

    def help(self) -> str:
        return (
            f"{self.brand_name} sends home-health summaries and maintenance reminders. {self.message_frequency} "
            f"Help: {self.support_email}. Reply STOP to unsubscribe. Privacy: {self.privacy_url} Terms: {self.terms_url}"
        )

    def opt_out(self) -> str:
        return f"{self.brand_name}: You have been unsubscribed and will receive no more messages. Reply START to re-enroll."

    def pending(self) -> str:
        return f"{self.brand_name}: Reply YES to confirm enrollment, or STOP to cancel."


class ComplianceService:
    def __init__(self, repository: Repository, provider: SMSProvider, templates: ComplianceTemplates,
                 coach: CoachService, preference_defaults: dict | None = None) -> None:
        self.repository = repository
        self.provider = provider
        self.templates = templates
        self.coach = coach
        self.preference_defaults = preference_defaults or {}

    def _send(self, phone: str, body: str, kind: str, at: datetime) -> ConversationMessage:
        try:
            provider_id, raw_status = self.provider.send(phone, body)
            status = DeliveryStatus(raw_status) if raw_status in DeliveryStatus._value2member_map_ else DeliveryStatus.QUEUED
        except Exception:
            self.repository.add_message(ConversationMessage(
                phone, MessageDirection.OUTBOUND, body, at, DeliveryStatus.FAILED, kind=kind,
            ))
            logger.exception("outgoing_compliance_sms_failed", extra={
                "event": "sms.error", "phone": masked_phone(phone), "kind": kind,
            })
            raise
        message = self.repository.add_message(ConversationMessage(
            phone, MessageDirection.OUTBOUND, body, at, status, provider_id, kind,
        ))
        logger.info("outgoing_compliance_sms", extra={
            "event": "sms.outbound", "phone": masked_phone(phone), "kind": kind,
            "status": status.value, "provider_message_id": provider_id,
        })
        return message

    def _event(self, phone: str, event_type: ConsentEventType, at: datetime,
               source_ip: str | None, user_agent: str | None) -> ConsentEvent:
        return self.repository.add_consent_event(ConsentEvent(
            phone, event_type, at, "sms_keyword", self.templates.disclosure_version, source_ip, user_agent,
        ))

    def process_inbound(self, phone: str, body: str, at: datetime | None = None,
                        provider_message_id: str | None = None, source_ip: str | None = None,
                        user_agent: str | None = None, response_already_sent: bool = False) -> ConversationMessage | None:
        at = at or datetime.now(timezone.utc)
        command = body.strip().upper()
        self.repository.add_message(ConversationMessage(
            phone, MessageDirection.INBOUND, body, at, DeliveryStatus.RECEIVED, provider_message_id,
            kind="compliance" if command in STOP_COMMANDS | START_COMMANDS | {"YES", "HELP"} else "conversation",
        ))
        summary = self.repository.consent_summary(phone)
        logger.info("compliance_command", extra={
            "event": "sms.compliance", "phone": masked_phone(phone),
            "command": command if command in STOP_COMMANDS | START_COMMANDS | {"YES", "HELP"} else "OTHER",
            "prior_status": summary.status.value,
        })
        if command in STOP_COMMANDS:
            self._event(phone, ConsentEventType.OPTED_OUT, at, source_ip, user_agent)
            return None if response_already_sent else self._send(phone, self.templates.opt_out(), "opt_out", at)
        if command in START_COMMANDS:
            if summary.status is ConsentStatus.ACTIVE:
                return None if response_already_sent else self._send(phone, self.templates.confirmation(), "compliance", at)
            self._event(phone, ConsentEventType.OPT_IN_REQUESTED, at, source_ip, user_agent)
            if self.repository.get_preferences(phone) is None:
                self.repository.save_preferences(MessagingPreferences(phone, **self.preference_defaults))
            return None if response_already_sent else self._send(phone, self.templates.opt_in_request(), "opt_in_request", at)
        if command == "YES":
            if summary.status is ConsentStatus.PENDING:
                self._event(phone, ConsentEventType.CONSENT_CONFIRMED, at, source_ip, user_agent)
                return None if response_already_sent else self._send(phone, self.templates.confirmation(), "opt_in_confirmation", at)
            if summary.status is ConsentStatus.ACTIVE:
                return None if response_already_sent else self._send(phone, self.templates.confirmation(), "compliance", at)
            if summary.status is ConsentStatus.OPTED_OUT:
                return None
            return self._send(phone, self.templates.pending(), "compliance", at)
        if command == "HELP":
            return None if response_already_sent else self._send(phone, self.templates.help(), "help", at)
        if summary.status is ConsentStatus.ACTIVE:
            return self.coach.process_inbound(phone, body, at, provider_message_id, record_inbound=False)
        if summary.status is ConsentStatus.PENDING:
            return self._send(phone, self.templates.pending(), "compliance", at)
        return None
