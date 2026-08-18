import logging
from datetime import datetime, timezone

from whackamole.domain import Completion, ConsentStatus, ConversationMessage, DeliveryStatus, MessageDirection
from whackamole.messaging.parser import CompletionParser
from whackamole.messaging.providers import SMSProvider
from whackamole.messaging.templates import CONFIRMATION_OPENERS, EVENING_MESSAGES, MORNING_OPENERS, NO_WORK_REPLIES
from whackamole.repositories import Repository
from whackamole.services import HealthService, RecoveryPlanner
from whackamole.config.logging import masked_phone


logger = logging.getLogger(__name__)


def health_label(value: float) -> str:
    if value >= 90:
        return "Excellent"
    if value >= 75:
        return "Comfortable"
    if value >= 50:
        return "Recovering"
    return "Needs attention"


class ConsentRequiredError(RuntimeError):
    pass


class CoachService:
    def __init__(self, repository: Repository, provider: SMSProvider, parser: CompletionParser | None = None,
                 brand_name: str = "Project Whack-a-Mole") -> None:
        self.repository = repository
        self.provider = provider
        self.parser = parser or CompletionParser()
        self.brand_name = brand_name

    def _variation(self, values: tuple[str, ...], phone: str) -> str:
        return values[len(self.repository.list_messages(phone, 500)) % len(values)]

    def send(self, phone: str, body: str, kind: str = "conversation", at: datetime | None = None) -> ConversationMessage:
        at = at or datetime.now(timezone.utc)
        if self.repository.consent_summary(phone).status is not ConsentStatus.ACTIVE:
            raise ConsentRequiredError("active SMS consent is required")
        try:
            provider_id, raw_status = self.provider.send(phone, body)
            status = DeliveryStatus(raw_status) if raw_status in DeliveryStatus._value2member_map_ else DeliveryStatus.QUEUED
        except Exception:
            self.repository.add_message(ConversationMessage(phone, MessageDirection.OUTBOUND, body, at, DeliveryStatus.FAILED, kind=kind))
            logger.exception("outgoing_sms_failed", extra={
                "event": "sms.error", "phone": masked_phone(phone), "kind": kind,
            })
            raise
        message = self.repository.add_message(ConversationMessage(
            phone, MessageDirection.OUTBOUND, body, at, status, provider_id, kind,
        ))
        logger.info("outgoing_sms", extra={
            "event": "sms.outbound", "phone": masked_phone(phone), "kind": kind,
            "status": status.value, "provider_message_id": provider_id,
        })
        return message

    def morning_text(self, phone: str, at: datetime, minutes: int) -> str:
        snapshot = HealthService(self.repository).snapshot(at)
        candidates = RecoveryPlanner(self.repository).recommend(snapshot)
        selected = []
        remaining = float(minutes)
        for action in candidates:
            if len(selected) == 3:
                break
            if action.estimated_completion_minutes <= remaining:
                selected.append(action)
                remaining -= action.estimated_completion_minutes
        opener = self._variation(MORNING_OPENERS, phone)
        if not selected:
            return f"{self.brand_name}: {opener}\n\nHome Health\n{snapshot.home_health:.0f}% — {health_label(snapshot.home_health)}\n\nNothing urgent fits your {minutes}-minute plan today. Have a great day!\n\nReply STOP to unsubscribe."
        chores = "\n".join(f"• {action.display_name} ({action.estimated_completion_minutes:g} min)" for action in selected)
        projected = min(100, snapshot.home_health + sum(action.estimated_home_improvement for action in selected))
        return (f"{self.brand_name}: {opener}\n\nHome Health\n{snapshot.home_health:.0f}% — {health_label(snapshot.home_health)}\n\n"
                f"If you have about {minutes} minutes today, these would make the biggest difference:\n\n{chores}\n\n"
                f"Projected Home Health\n{snapshot.home_health:.0f}% → {projected:.0f}%\n\nHave a great day!\n\nReply STOP to unsubscribe.")

    def send_morning(self, phone: str, at: datetime, minutes: int) -> ConversationMessage:
        return self.send(phone, self.morning_text(phone, at, minutes), "morning", at)

    def send_evening(self, phone: str, at: datetime) -> ConversationMessage:
        body = f"{self.brand_name}: {self._variation(EVENING_MESSAGES, phone)}\n\nReply STOP to unsubscribe."
        return self.send(phone, body, "evening", at)

    def process_inbound(self, phone: str, body: str, at: datetime | None = None,
                        provider_message_id: str | None = None, record_inbound: bool = True) -> ConversationMessage:
        at = at or datetime.now(timezone.utc)
        if self.repository.consent_summary(phone).status is not ConsentStatus.ACTIVE:
            raise ConsentRequiredError("active SMS consent is required")
        if record_inbound:
            self.repository.add_message(ConversationMessage(
                phone, MessageDirection.INBOUND, body, at, DeliveryStatus.RECEIVED, provider_message_id,
            ))
        # Imported lazily to keep the transport module independent of coaching-provider setup.
        from whackamole.coaching.service import CoachingService
        understood = CoachingService(self.repository).understand_completion(body)
        result = self.parser.parse(body, self.repository.list_items())
        if result.no_work or understood.scope == "no_work":
            logger.info("completion_parser_no_work", extra={
                "event": "sms.parse_no_work", "phone": masked_phone(phone),
            })
            reply = f"{self.brand_name}: {self._variation(NO_WORK_REPLIES, phone)}"
        elif understood.follow_up and understood.confidence > 0:
            logger.warning("completion_parser_ambiguous", extra={
                "event": "sms.parse_failed", "phone": masked_phone(phone), "reason": "ambiguous",
            })
            reply = f"{self.brand_name}: {understood.follow_up}"
        elif not understood.item_ids:
            logger.warning("completion_parser_no_match", extra={
                "event": "sms.parse_failed", "phone": masked_phone(phone), "reason": "no_match",
            })
            reply = f"{self.brand_name}: I couldn't match that to a maintenance task yet. Could you name the room or task another way?"
        else:
            before = HealthService(self.repository).snapshot(at)
            items = {item.identifier: item for item in self.repository.list_items()}
            notes = f"Reported duration: {understood.duration_minutes:g} minutes" if understood.duration_minutes else None
            for item_id in understood.item_ids:
                self.repository.add_completion(Completion(item_id, at, "sms", notes))
            after = HealthService(self.repository).snapshot(at)
            area = self.repository.get_area(items[understood.item_ids[0]].area_id)
            opener = self._variation(CONFIRMATION_OPENERS, phone)
            reply = (f"{self.brand_name}: {opener}\n\n{area.display_name} health is now {after.area_health[area.identifier]:.0f}%.\n\n"
                     f"Overall Home Health\n{before.home_health:.0f}% → {after.home_health:.0f}%")
        if "Reply STOP" not in reply:
            reply += "\n\nReply STOP to unsubscribe."
        return self.send(phone, reply, "confirmation", at)
