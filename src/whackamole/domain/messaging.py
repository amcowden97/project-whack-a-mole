from dataclasses import dataclass
from datetime import datetime, time
from enum import StrEnum
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class MessageDirection(StrEnum):
    INBOUND = "inbound"
    OUTBOUND = "outbound"


class DeliveryStatus(StrEnum):
    ACCEPTED = "accepted"
    SCHEDULED = "scheduled"
    RECEIVED = "received"
    QUEUED = "queued"
    SENDING = "sending"
    SENT = "sent"
    DELIVERED = "delivered"
    UNDELIVERED = "undelivered"
    FAILED = "failed"
    CANCELED = "canceled"
    READ = "read"


@dataclass(frozen=True, slots=True)
class MessagingPreferences:
    phone_number: str
    channel: str = "sms"
    morning_enabled: bool = True
    evening_enabled: bool = False
    morning_time: time = time(8, 0)
    evening_time: time = time(19, 0)
    timezone: str = "UTC"
    quiet_hours_start: time | None = None
    quiet_hours_end: time | None = None
    daily_minutes: int = 15

    def __post_init__(self) -> None:
        if not self.phone_number.strip():
            raise ValueError("phone_number is required")
        if self.channel != "sms":
            raise ValueError("only the sms channel is currently supported")
        if not 1 <= self.daily_minutes <= 240:
            raise ValueError("daily_minutes must be between 1 and 240")
        try:
            ZoneInfo(self.timezone)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("timezone must be a valid IANA time zone") from exc
        if (self.quiet_hours_start is None) != (self.quiet_hours_end is None):
            raise ValueError("both quiet hour boundaries must be provided")


@dataclass(frozen=True, slots=True)
class ConversationMessage:
    phone_number: str
    direction: MessageDirection
    body: str
    timestamp: datetime
    status: DeliveryStatus
    provider_message_id: str | None = None
    kind: str = "conversation"
    identifier: int | None = None

    def __post_init__(self) -> None:
        if not self.phone_number.strip() or not self.body.strip():
            raise ValueError("phone_number and body are required")
        if self.timestamp.tzinfo is None:
            raise ValueError("timestamp must include timezone information")
